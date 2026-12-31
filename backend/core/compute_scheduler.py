from __future__ import annotations

import asyncio
import os
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from dataclasses import dataclass, asdict
from typing import Any, Callable, Iterable


def _available_cores() -> list[int]:
    if hasattr(os, "sched_getaffinity"):
        try:
            cores = sorted(os.sched_getaffinity(0))
            if cores:
                return cores
        except OSError:
            pass
    return list(range(os.cpu_count() or 4))


def _pin_worker(core_ids: tuple[int, ...]) -> None:
    """Pin a worker process to its assigned CPU cores and prevent OpenMP oversubscription."""
    os.environ["OMP_NUM_THREADS"] = "1"
    os.environ["OPENBLAS_NUM_THREADS"] = "1"
    os.environ["MKL_NUM_THREADS"] = "1"
    if core_ids and hasattr(os, "sched_setaffinity"):
        try:
            os.sched_setaffinity(0, set(core_ids))
        except OSError:
            pass


@dataclass(frozen=True)
class ComputePlan:
    total_cores: int
    os_ui_cores: tuple[int, ...]
    rdkit_2d_cores: tuple[int, ...]
    pose_qc_cores: tuple[int, ...]
    interactions_cores: tuple[int, ...]
    project_io_cores: tuple[int, ...]
    docking_cores: tuple[int, ...]

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["counts"] = {
            "os_ui": len(self.os_ui_cores),
            "rdkit_2d": len(self.rdkit_2d_cores),
            "pose_qc": len(self.pose_qc_cores),
            "interactions": len(self.interactions_cores),
            "project_io": len(self.project_io_cores),
            "docking": len(self.docking_cores),
        }
        return d


def build_compute_plan(
    available: Iterable[int] | None = None,
    docking_max_cap: int = 16,
) -> ComputePlan:
    cores = sorted(available) if available is not None else _available_cores()
    n = len(cores)

    if n <= 6:
        os_n, r2d_n, qc_n, inter_n, io_n = 1, 1, 1, 1, 0
    elif n < 12:
        os_n, r2d_n, qc_n, inter_n, io_n = 1, 1, 1, 1, 0
    elif n < 20:
        # 12–19 cores (e.g., 14-core laptop): 2 OS/UI + 2 2D + 2 QC + 2 Interactions = 8 reserved, rest for docking
        os_n, r2d_n, qc_n, inter_n, io_n = 2, 2, 2, 2, 0
    elif n < 30:
        os_n, r2d_n, qc_n, inter_n, io_n = 2, 2, 2, 2, 2
    else:
        os_n, r2d_n, qc_n, inter_n, io_n = 2, 4, 4, 4, 2

    idx = 0
    def take(count: int) -> tuple[int, ...]:
        nonlocal idx
        sl = tuple(cores[idx : idx + count])
        idx += count
        return sl

    os_ui = take(os_n)
    rdkit_2d = take(r2d_n) or os_ui
    pose_qc = take(qc_n) or os_ui
    interactions = take(inter_n) or os_ui
    project_io = take(io_n) if io_n else (rdkit_2d + pose_qc)

    remaining = tuple(cores[idx:])
    if not remaining:
        docking = tuple(cores[-max(1, n // 2):])
    else:
        docking = remaining[:docking_max_cap]

    return ComputePlan(
        total_cores=n,
        os_ui_cores=os_ui,
        rdkit_2d_cores=rdkit_2d,
        pose_qc_cores=pose_qc,
        interactions_cores=interactions,
        project_io_cores=project_io,
        docking_cores=docking,
    )


class ComputeScheduler:
    """Lazy, isolated per-lane worker pools with Linux CPU affinity pinning."""

    def __init__(self, plan: ComputePlan | None = None) -> None:
        self.plan = plan or build_compute_plan()
        self._pools: dict[str, ProcessPoolExecutor] = {}
        self._io_pool: ThreadPoolExecutor | None = None
        self._interaction_sem: asyncio.Semaphore | None = None

    def _get_pool(self, lane: str, core_ids: tuple[int, ...]) -> ProcessPoolExecutor:
        pool = self._pools.get(lane)
        if pool is None:
            pool = ProcessPoolExecutor(
                max_workers=max(1, len(core_ids)),
                initializer=_pin_worker,
                initargs=(core_ids,),
            )
            self._pools[lane] = pool
        return pool

    async def run_rdkit_2d(self, fn: Callable[..., Any], *args: Any) -> Any:
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(self._get_pool("rdkit_2d", self.plan.rdkit_2d_cores), fn, *args)

    async def run_pose_qc(self, fn: Callable[..., Any], *args: Any) -> Any:
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(self._get_pool("pose_qc", self.plan.pose_qc_cores), fn, *args)

    async def run_project_io(self, fn: Callable[..., Any], *args: Any) -> Any:
        if self._io_pool is None:
            self._io_pool = ThreadPoolExecutor(max_workers=max(2, len(self.plan.project_io_cores)))
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(self._io_pool, fn, *args)

    def interaction_semaphore(self) -> asyncio.Semaphore:
        if self._interaction_sem is None:
            self._interaction_sem = asyncio.Semaphore(max(1, len(self.plan.interactions_cores)))
        return self._interaction_sem

    def preexec_pin_docking(self) -> Callable[[], None]:
        cores = set(self.plan.docking_cores)
        def _pin() -> None:
            if cores and hasattr(os, "sched_setaffinity"):
                try:
                    os.sched_setaffinity(0, cores)
                except OSError:
                    pass
        return _pin

    def preexec_pin_interactions(self) -> Callable[[], None]:
        cores = set(self.plan.interactions_cores)
        def _pin() -> None:
            if cores and hasattr(os, "sched_setaffinity"):
                try:
                    os.sched_setaffinity(0, cores)
                except OSError:
                    pass
        return _pin

    def shutdown(self) -> None:
        for pool in self._pools.values():
            pool.shutdown(wait=False, cancel_futures=True)
        self._pools.clear()
        if self._io_pool is not None:
            self._io_pool.shutdown(wait=False, cancel_futures=True)
            self._io_pool = None



    def _preexec_for(self, cores: tuple[int, ...]) -> Callable[[], None]:
        core_set = set(cores)
        def _pin() -> None:
            os.environ["OMP_NUM_THREADS"] = "1"
            os.environ["OPENBLAS_NUM_THREADS"] = "1"
            os.environ["MKL_NUM_THREADS"] = "1"
            if core_set and hasattr(os, "sched_setaffinity"):
                try:
                    os.sched_setaffinity(0, core_set)
                except OSError:
                    pass
        return _pin

    def preexec_pin_rdkit_2d(self) -> Callable[[], None]:
        return self._preexec_for(self.plan.rdkit_2d_cores)

    def preexec_pin_pose_qc(self) -> Callable[[], None]:
        return self._preexec_for(self.plan.pose_qc_cores)

    def pin_kwargs(self, lane: str, runner: Any) -> dict[str, Any]:
        """Return {'preexec_fn': ...} only for real subprocess calls on Linux (test-mock safe)."""
        if not hasattr(os, "sched_setaffinity"):
            return {}
        if getattr(runner, "__module__", "") != "subprocess":
            return {}
        lane_map = {
            "docking": self.plan.docking_cores,
            "rdkit_2d": self.plan.rdkit_2d_cores,
            "pose_qc": self.plan.pose_qc_cores,
            "interactions": self.plan.interactions_cores,
            "project_io": self.plan.project_io_cores,
        }
        cores = lane_map.get(lane)
        return {"preexec_fn": self._preexec_for(cores)} if cores else {}


scheduler = ComputeScheduler()
