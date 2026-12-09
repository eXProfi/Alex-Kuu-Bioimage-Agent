"""Protect portable connection invariants, not the wording of policy documents."""
from __future__ import annotations

import copy
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/validate_module_contract.py"
spec = importlib.util.spec_from_file_location("module_contract_checker", SCRIPT)
checker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(checker)


def manifest():
    return {
        "protocol": "modular-app/1", "id": "org.example.viewer", "version": "1.0.0",
        "host_api": {"major": 1, "min_minor": 0, "max_minor": 1},
        "execution": "native", "presentation": "none",
        "provides": [{"id": "org.example.viewer", "major": 1, "minor": 0}],
        "requires": [], "permissions": ["resource.read"],
        "operations": [{"id": "org.example.viewer.open", "kind": "command",
                        "input_schema": "urn:example:open:input:1",
                        "output_schema": "urn:example:open:output:1",
                        "required_grants": ["resource.read"]}],
        "events": [],
    }


def request(name="host.handshake", schema="urn:modular-app:handshake:input:1", payload=None):
    return {"protocol": "modular-app/1", "kind": "command", "id": "req-1",
            "source": "org.example.viewer", "target": "$host", "name": name,
            "schema": schema, "payload": {"manifest": manifest()} if payload is None else payload,
            "timeout_ms": 1000}


def presentation():
    colors = "surface panel text muted_text icon border accent on_accent selection focus disabled error warning success".split()
    return {"version": 1, "epoch": "s1", "revision": 2, "style_id": "org.example.style",
            "color_scheme": "dark", "colors": {key: "#112233" for key in colors},
            "typography": {"family": ["system-ui"], "size": 16, "line_height": 1.5, "weight": 400},
            "geometry": {"spacing_unit": 4, "control_height": 36, "control_radius": 6, "panel_radius": 8},
            "control_variant": "outlined", "density": "comfortable", "icon_set": "org.example.icons",
            "locale": "ru-RU", "direction": "ltr", "contrast": "normal", "motion": "reduced"}


class ModuleContractTests(unittest.TestCase):
    def test_manifest_and_handshake_accept_the_frozen_profile(self):
        self.assertEqual(checker.validate_contract("manifest", manifest()), [])
        self.assertEqual(checker.validate_contract("message", request()), [])

    def test_manifest_semantics_do_not_accept_schema_shaped_incompatibility(self):
        cases = []
        bad = manifest(); bad["host_api"]["min_minor"] = 2; cases.append(bad)
        bad = manifest(); bad["provides"].append(dict(bad["provides"][0], minor=2)); cases.append(bad)
        bad = manifest(); bad["requires"] = [{"id": "host.data", "major": 1, "min_minor": 0, "optional": True}] * 2; cases.append(bad)
        bad = manifest(); bad["operations"][0]["id"] = "other.module.open"; cases.append(bad)
        bad = manifest(); bad["provides"][0]["id"] = "other.module"; cases.append(bad)
        bad = manifest(); bad["id"] = "host.viewer"; cases.append(bad)
        bad = manifest(); bad["operations"][0]["required_grants"] = ["resource.write"]; cases.append(bad)
        for value in cases:
            with self.subTest(value=value):
                self.assertTrue(checker.validate_contract("manifest", value))

    def test_handshake_checks_the_embedded_manifest_semantics(self):
        value = request()
        value["payload"]["manifest"]["host_api"]["max_minor"] = -1
        self.assertTrue(checker.validate_contract("message", value))
        value = request()
        value["payload"]["manifest"]["operations"][0]["required_grants"] = ["file.write"]
        self.assertTrue(checker.validate_contract("message", value))

    def test_known_operation_cannot_select_an_unrelated_schema_or_kind(self):
        for changes in ({"schema": "urn:example:fake:1"}, {"kind": "query"}):
            with self.subTest(changes=changes):
                self.assertTrue(checker.validate_contract("message", {**request(), **changes}))

    def test_core_payload_is_checked_in_addition_to_the_envelope(self):
        self.assertTrue(checker.validate_contract("message", request(payload={"manifest": {}})))
        self.assertTrue(checker.validate_contract("message", request("host.cancel", "urn:modular-app:cancel:input:1", {})))

    def test_observation_commands_and_result_bindings(self):
        valid = request("host.observe", "urn:modular-app:observe:input:1", {"stream": "host.presentation"})
        self.assertEqual(checker.validate_contract("message", valid), [])
        result = {k: v for k, v in valid.items() if k != "timeout_ms"}
        result.update(kind="result", id="res-1", reply_to="req-1", source="$host",
                      target="org.example.viewer", schema="urn:modular-app:observe:output:1",
                      payload={"subscription_id": "sub-1", "cursor": {"stream": "org.example.data", "epoch": "s1", "revision": 0},
                               "snapshot_schema": "urn:example:data:1", "snapshot": {}})
        self.assertEqual(checker.validate_contract("message", result), [])
        result["schema"] = "urn:modular-app:ack:1"
        self.assertTrue(checker.validate_contract("message", result))

    def test_core_error_stays_an_error_instead_of_a_success_payload(self):
        value = {k: v for k, v in request().items() if k != "timeout_ms"}
        value.update(kind="error", reply_to="req-0", schema="urn:modular-app:error:1",
                     source="$host", target="org.example.viewer",
                     payload={"code": "unauthorized", "message": "Denied", "retryable": False})
        self.assertEqual(checker.validate_contract("message", value), [])

    def test_presentation_event_requires_the_full_context_and_matching_cursor(self):
        value = {"protocol": "modular-app/1", "kind": "event", "id": "event-1", "source": "$host",
                 "target": "org.example.viewer", "name": "host.presentation.changed",
                 "schema": "urn:modular-app:presentation:1", "payload": presentation(),
                 "state": {"stream": "host.presentation", "epoch": "s1", "revision": 2}, "subscription_id": "sub-1"}
        self.assertEqual(checker.validate_contract("message", value), [])
        for changes in ({"revision": 3}, {"epoch": "another"}, {"stream": "other.stream"}):
            bad = copy.deepcopy(value)
            bad["state"].update(changes)
            with self.subTest(changes=changes):
                self.assertTrue(checker.validate_contract("message", bad))
        del value["payload"]["colors"]["focus"]
        self.assertTrue(checker.validate_contract("message", value))

    def test_observed_presentation_snapshot_matches_its_cursor(self):
        value = {k: v for k, v in request().items() if k != "timeout_ms"}
        value.update(kind="result", reply_to="req-0", name="host.observe",
                     source="$host", target="org.example.viewer",
                     schema="urn:modular-app:observe:output:1",
                     payload={"subscription_id": "sub-1", "cursor": {"stream": "host.presentation", "epoch": "s1", "revision": 2},
                              "snapshot_schema": "urn:modular-app:presentation:1", "snapshot": presentation()})
        self.assertEqual(checker.validate_contract("message", value), [])
        value["payload"]["snapshot"]["revision"] = 1
        self.assertTrue(checker.validate_contract("message", value))

    def test_unknown_domain_operation_has_only_portable_shape_acceptance(self):
        value = request("org.example.viewer.open", "urn:example:open:input:1", {"resource_id": "r1"})
        self.assertEqual(checker.validate_contract("message", value), [])
        self.assertTrue(checker.validate_contract("message", {**value, "target": "*"}))

    def test_direct_python_values_and_core_routing_are_not_portable_by_accident(self):
        value = request("org.example.viewer.open", "urn:example:open:input:1", {"x": float('nan')})
        self.assertTrue(checker.validate_contract("message", value))
        value["payload"] = {1: "not a JSON object key"}
        self.assertTrue(checker.validate_contract("message", value))
        self.assertTrue(checker.validate_contract("message", {**request(), "target": "org.example.other"}))

    def test_json_loader_rejects_ambiguous_or_nonfinite_input(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "bad.json"
            for text in ('{"id":1,"id":2}', '{"v":NaN}', '{"v":Infinity}', '{"v":1e9999}', '[' * 65 + '0' + ']' * 65):
                with self.subTest(text=text):
                    path.write_text(text, encoding="utf-8")
                    with self.assertRaises(ValueError):
                        checker.load_document(path)

    def test_portable_integers_keep_exact_safe_range_and_declared_decimal_strings(self):
        safe = 9007199254740991
        for value in (-safe, safe, True, False, 1.5, float(safe + 1)):
            with self.subTest(value=value):
                message = request('org.example.viewer.open', 'urn:example:open:input:1', {'value': value})
                self.assertEqual(checker.validate_contract('message', message), [])
        for value in (-safe - 1, safe + 1):
            with self.subTest(value=value):
                message = request('org.example.viewer.open', 'urn:example:open:input:1', {'value': value})
                self.assertTrue(any('safe range' in error for error in checker.validate_contract('message', message)))
                # A domain that declares decimal strings can preserve exact values.
                message['payload']['value'] = str(value)
                self.assertEqual(checker.validate_contract('message', message), [])
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'integer.json'
            for value in (-safe, safe):
                path.write_text(json.dumps({'value': value}), encoding='utf-8')
                self.assertEqual(checker.load_document(path), {'value': value})
            for value in (-safe - 1, safe + 1):
                path.write_text(json.dumps({'value': value}), encoding='utf-8')
                with self.assertRaisesRegex(ValueError, 'safe range'):
                    checker.load_document(path)

    def test_json_loader_preserves_unicode_and_bounds_bytes(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "unicode.json"
            path.write_text('{"title":"Hello, \u4e16\u754c"}', encoding="utf-8-sig")
            self.assertEqual(checker.load_document(path)["title"], "Hello, \u4e16\u754c")
            with self.assertRaises(ValueError):
                checker.load_document(path, max_bytes=4)

    def test_cli_works_from_another_cwd_and_reports_shape_scope(self):
        with tempfile.TemporaryDirectory(prefix="module proof ") as directory:
            path = Path(directory) / "record.json"
            value = request("org.example.viewer.open", "urn:example:open:input:1", {})
            path.write_text(json.dumps(value), encoding="utf-8")
            result = subprocess.run([sys.executable, "-B", str(SCRIPT), "--kind", "message", "--input", str(path)],
                                    cwd=directory, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("domain", result.stdout.lower())
            path.write_text('{"protocol":"broken"}', encoding="utf-8")
            result = subprocess.run([sys.executable, "-B", str(SCRIPT), "--kind", "manifest", "--input", str(path)],
                                    cwd=directory, capture_output=True, text=True)
            self.assertEqual(result.returncode, 1)
            self.assertNotIn("Traceback", result.stderr)


if __name__ == "__main__":
    unittest.main()
