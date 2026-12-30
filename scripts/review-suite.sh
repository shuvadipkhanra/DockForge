#!/usr/bin/env bash
# Shared selection and isolation for review qualification. No scientific suites.
review_python_tests=(
  tests/test_archives.py
  tests/test_corrective_integrity.py
  tests/test_demo_cancellation.py
  tests/test_demo_jobs.py
  tests/test_health.py
  tests/test_prep_qc_reproducibility.py
  tests/test_imported_records.py
  tests/test_original_bytes.py
  tests/test_project_isolation.py
  tests/test_project_record_association.py
  tests/test_project_summary.py
  tests/test_projects.py
  tests/test_review_environment.py
      tests/test_auth_multiuser.py
  tests/test_review_integrity.py
  tests/test_storage_security.py
  tests/test_workspace_persistence.py
  tests/test_workspace_preferences.py
  tests/test_wiring_guard.py
  tests/test_report_redesign.py
)
review_node_tests=(
  tests/test_annotation_contract.cjs
  tests/test_archive_recovery_ui.cjs
  tests/test_comparison_ui.cjs
  tests/test_figure_presentation.cjs
  tests/test_figure_recovery.cjs
  tests/test_final_visualization.cjs
  tests/test_fullinput_integrity_ui.cjs
  tests/test_gs11_ui_controls.cjs
  tests/test_gs22_integrity.cjs
  tests/test_new_project_ui.cjs
  tests/test_original_bytes_ui.cjs
  tests/test_pose_downloads.cjs
  tests/test_pose_view_architecture.cjs
  tests/test_premium_ui.cjs
  tests/test_professional_frontend.cjs
  tests/test_project_isolation_ui.cjs
  tests/test_review_dropzones.cjs
  tests/test_server_status_ui.cjs
  tests/test_smart_navigation.cjs
  tests/test_smart_workspace.cjs
  tests/test_studio_settings.cjs
  tests/test_studio_workspace_integration.cjs
  tests/test_unverified_record_ui.cjs
  tests/test_visual_declutter.cjs
  tests/test_visual_refinement.cjs
  tests/test_visual_workspace.cjs
  tests/test_workspace_ui.cjs
)
excluded_review_tests=(
  tests/test_engine_api.py
  tests/test_engine_core.py
  tests/test_engine_cpu_gpu.py
  tests/test_engine_full_inputs.py
  tests/test_engine_monitoring.py
  tests/test_engine_output_api.py
  tests/test_engine_project_link.py
  tests/test_engine_results_integration.py
  tests/test_fullinput_error_integrity.py
  tests/test_prolif_runtime.py
  tests/test_pandamap.py
  tests/test_qc_api.py
  tests/test_matrix_api.py
  tests/test_redock_bench_api.py
  tests/test_redock_calibrate_api.py
  tests/test_prep_api.py
  tests/test_depict_api.py
  tests/test_multi_engine_stage1.py
  tests/test_multi_engine_stage2.py
  tests/test_consensus_stage3.py
  tests/test_copilot_phase5.py
  tests/test_vina_chemistry_qc.py
  tests/test_hardware_profile.py
  tests/test_virtual_scoring.py
  tests/test_screening_vsw.py
  tests/test_q1_scientific_metrics.py
  tests/test_atomdock_explain.py
  tests/test_stage4_results_ui.cjs
  tests/test_stage6_prolif_ui.cjs
  tests/test_multi_engine_stage3_ui.cjs
  tests/test_multi_engine_stage4_ui.cjs
  tests/test_multi_engine_stage5_queue_ui.cjs
  tests/test_phase4_publication_plots_ui.cjs
  tests/test_virtual_scoring_ui.cjs
  tests/test_compute_and_auto_qc_ui.cjs
  tests/test_frontend_integrity_guards.cjs
  tests/test_screening_vsw_ui.cjs
  tests/test_analytics_api.py
  tests/test_enrichment.py
  tests/test_ensemble_qc.py
  tests/test_gnina_engine_wrapper.py
  tests/test_posebusters_batch.py
  tests/test_posebusters_runner.py
  tests/test_report_phase3_bundle.py
  tests/test_strucora_pdb_handoff.py
)

validate_review_selection() {
  local file
  local -A seen=()
  for file in "${review_python_tests[@]}" "${review_node_tests[@]}" "${excluded_review_tests[@]}"; do
    if [[ ! -f $file || ${seen[$file]+yes} ]]; then
      echo "Review test inventory missing or duplicate: $file" >&2; return 1
    fi
    seen[$file]=1
  done
  for file in tests/test_*.py tests/*.cjs; do
    if [[ ! ${seen[$file]+yes} ]]; then
      echo "Unclassified review test: $file; review scope before execution." >&2; return 1
    fi
  done
}

setup_review_workspace() {
  qualification_workspace=$(mktemp -d /tmp/gnina-review-qualification.XXXXXX) || return 1
  mkdir -p "$qualification_workspace"/{workspace,config,tmp,home,xdg-config,xdg-data} || return 1
  export GNINA_STUDIO_WORKSPACE="$qualification_workspace/workspace"
  export GNINA_STUDIO_WORKSPACE_CONFIG="$qualification_workspace/config/workspace.json"
  export TMPDIR="$qualification_workspace/tmp"
  unset GNINA_STUDIO_ENGINE_ENABLED GNINA_STUDIO_GNINA_PATH GNINA_STUDIO_GNINA_SHA256 GNINA_STUDIO_GPU_UUID GNINA_STUDIO_ENGINE_TIMEOUT_SECONDS GNINA_STUDIO_ENGINE_LIBRARY_PATH GNINA_STUDIO_NVIDIA_SMI
}

run_gate() {
  local label="$1" rc
  shift
  printf '\n=== %s ===\n' "$label"
  "$@"
  rc=$?
  printf '=== %s exit: %s ===\n' "$label" "$rc"
  if (( rc != 0 )); then failed=1; fi
  return 0
}

run_distribution() (
  unset GNINA_STUDIO_WORKSPACE_CONFIG GNINA_STUDIO_WORKSPACE
  export HOME="$qualification_workspace/home" XDG_CONFIG_HOME="$qualification_workspace/xdg-config" XDG_DATA_HOME="$qualification_workspace/xdg-data"
  review_python -m pytest -q -p no:cacheprovider "$@"
)
