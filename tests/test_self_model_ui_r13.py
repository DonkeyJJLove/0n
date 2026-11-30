"""Run production self-model controls against a strict, isolated DOM surrogate."""
import json
from pathlib import Path
import shutil
import subprocess
import unittest


class SelfModelUIR13Tests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node.js is unavailable")
    def test_identity_help_observation_and_transient_projection_contracts(self):
        root = Path(__file__).resolve().parents[1]
        result = subprocess.run(
            [shutil.which("node"), str(root / "tests/fixtures/r13_self_model_ui.cjs")],
            cwd=root, capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        report = json.loads(result.stdout.strip().splitlines()[-1])
        self.assertEqual(report["status"], "PASS")
        self.assertEqual(report["qualification"], "STRICT_DOM_SURROGATE_NOT_BROWSER_OR_LIVE_SAAS")
        self.assertGreaterEqual(report["checks_count"], 46)
        for check in (
            "repeated_scans_use_one_header_rail_with_unique_slots_and_no_left_scene_controls",
            "one_compact_trigger_opens_three_labeled_actions_and_component_title",
            "keyboard_navigation_and_escape_return_focus_without_reopening",
            "synchronous_native_popover_focus_restoration_cannot_reopen_dismissed_menu",
            "pointer_grace_bridges_trigger_and_flyout",
            "touch_click_toggle_and_outside_close",
            "fixed_flyout_clamps_to_viewport",
            "one_global_menu_switches_component_without_duplicate_popup",
            "flyout_uses_live_dialog_parent_and_closes_with_dialog",
            "tab_after_last_menu_action_stays_inside_active_dialog",
            "stale_project_and_unmounted_controls_cannot_dispatch_actions",
            "controls_are_form_safe_and_do_not_bubble_operator_gestures",
            "help_read_only_never_prepares_or_executes_inference",
            "help_header_places_artifact_control_before_final_close_button",
            "source_file_and_directory_help_keep_exact_typed_paths",
            "source_scene_roundtrip_reuses_typed_reference_not_transient_project_identity",
            "canonical_subject_resolution_is_read_only_and_preserves_operator_source_and_draft_artifact_identity",
            "source_operator_and_projected_views_resolve_same_canonical_subject_and_label",
            "projected_ui_component_subject_keeps_component_and_concrete_instance_context",
            "ordinary_artifact_projection_roundtrip_keeps_original_project_subject",
            "bound_context_menu_has_one_subject_named_compact_control_after_repeated_scans",
            "pointed_subject_binding_does_not_follow_unrelated_selection_changes",
            "bound_show_help_and_relations_dispatch_identical_canonical_subject_context",
            "bound_subject_menu_cannot_dispatch_after_operator_project_or_scene_changes",
            "large_draft_help_history_and_projection_use_bounded_post_bodies_not_url",
            "late_help_read_does_not_replace_new_subject",
            "late_prepare_does_not_cross_help_subjects",
            "explicit_prepare_validates_and_pins_user_budget_without_generation",
            "generation_is_explicit_single_flight_and_rejected_continuation_keeps_mission_budget",
            "observation_payload_has_only_contract_fields",
            "persistent_dom_controls_follow_current_project_instance",
            "project_remount_rebuilds_header_rails_without_duplicate_or_old_left_controls",
            "observation_unmount_tombstone_preserves_identity_and_releases_cache",
            "coverage_probe_requires_artifact_binding",
            "nested_named_section_without_significant_annotation_is_detected",
            "unmounted_definition_has_explicit_unsuccessful_reverse_location",
            "more_than_250_mounts_and_unmounts_report_in_bounded_complete_batches",
            "reverse_location_requires_exact_project_session_and_live_instance",
            "late_projection_does_not_replace_new_projection",
            "projection_suspends_and_restores_dialog_nodes_focus_and_help_context",
            "nested_help_during_projection_restores_original_subject_and_live_form_token",
            "late_projection_after_operator_project_change_is_discarded",
            "late_projection_after_same_project_draft_edit_is_discarded",
            "ten_projections_preserve_operator_state_and_form_nodes",
            "nested_projection_focus_and_face_use_real_parent_scope_without_reparenting_or_operator_edits",
            "projection_without_operator_project_returns_without_project_creation",
        ):
            self.assertIn(check, report["checks"])


if __name__ == "__main__":
    unittest.main()
