"""Pointed artifact identity and stable action order across scene representations."""
import json
from pathlib import Path
import shutil
import subprocess
import unittest


class ModelingActionsUIR13_2Tests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node.js is unavailable")
    def test_representation_keeps_identity_and_explicit_action_availability(self):
        root = Path(__file__).resolve().parents[1]
        result = subprocess.run(
            [shutil.which("node"), str(root / "tests/fixtures/modeling_actions_r13_ui2.cjs")],
            cwd=root, capture_output=True, text=True, timeout=20,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        report = json.loads(result.stdout.strip().splitlines()[-1])
        self.assertEqual(report["status"], "PASS")
        self.assertEqual(report["qualification"], "STRICT_DOM_SURROGATE_NOT_BROWSER")
        expected = {
            "opening_and_arrow_navigation_exclude_nested_compact_heading_trigger",
            "describe_operation_identity_stays_stable_while_original_command_targets_remain_bound",
            "context_caption_and_help_target_pointed_artifact_not_previous_selection_or_menu_component",
            "ordinary_artifact_projection_retains_complete_order_and_disables_project_mutations_with_reason",
            "exact_source_projection_reads_canonical_path_without_using_projected_id_for_operator_documentation",
            "source_adapter_retains_authoritative_repository_provenance",
            "ordinary_material_file_and_directory_keep_readonly_source_and_documentation_in_projection",
            "explicit_self_source_is_supported_but_unscoped_external_relative_binding_is_not",
            "ui_component_definition_remains_distinct_from_its_many_implementation_files",
            "stale_operator_control_cannot_mutate_colliding_projected_id",
            "relation_projection_retains_contract_action_order_without_mutating_operator",
            "scene_background_binds_scene_subject_without_reusing_selected_object",
        }
        self.assertTrue(expected.issubset(report["checks"]), report)


if __name__ == "__main__":
    unittest.main()
