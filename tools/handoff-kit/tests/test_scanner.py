import base64
import unittest

from nexus_handoff_kit.scanner import scan_text, scan_value


class ScannerTests(unittest.TestCase):
    def test_detects_credential_patterns_without_echoing_value(self):
        token = "gh" + "p_" + ("A" * 24)
        findings = scan_text(f"token={token}")
        self.assertIn("github-token", {finding.code for finding in findings})
        self.assertNotIn(token, "\n".join(finding.render() for finding in findings))

    def test_decodes_base64_before_scanning(self):
        email = "person" + "@" + "example.invalid"
        encoded = base64.b64encode(email.encode()).decode()
        findings = scan_text(encoded)
        self.assertIn("email-address", {finding.code for finding in findings})
        self.assertTrue(any("base64-decoded" in finding.source for finding in findings))

    def test_decodes_short_base64_before_scanning(self):
        findings = scan_text("YUBiLmNv")
        self.assertIn("email-address", {finding.code for finding in findings})

    def test_decodes_base64_with_text_whitespace(self):
        for whitespace in ("\n", "\t", "\r\n"):
            with self.subTest(whitespace=whitespace):
                encoded = base64.b64encode(("a@b.co" + whitespace).encode()).decode()
                self.assertIn("email-address", {finding.code for finding in scan_text(encoded)})

    def test_decodes_base64_that_looks_like_repo_slug(self):
        encoded = "bm8/IHBlcnNvbkBleGFtcGxlLmludmFsaWQu"
        findings = scan_text(encoded)
        self.assertIn("email-address", {finding.code for finding in findings})

    def test_decodes_mixed_url_encoded_text_before_scanning(self):
        findings = scan_text("person%40example.invalid")
        self.assertIn("email-address", {finding.code for finding in findings})
        self.assertTrue(any("url-decoded" in finding.source for finding in findings))

    def test_allows_git_shas(self):
        findings = scan_text("secret=0123456789abcdef0123456789abcdef01234567")
        self.assertFalse(findings)

    def test_uses_local_blocked_terms(self):
        findings = scan_text("InternalProduct", blocked_terms=("InternalProduct",))
        self.assertEqual(["blocked-term"], [finding.code for finding in findings])

    def test_detects_quoted_json_credential_keys(self):
        findings = scan_text('{"password": "Z9x8C7v6B5n4M3a2S1d0F6g5"}')
        self.assertIn("high-entropy-secret", {finding.code for finding in findings})

    def test_detects_quoted_metadata_labels(self):
        for text, code in (
            ('{"project_id": "sample-project-123"}', "cloud-project"),
            ('{"client name": "Jane Smith"}', "real-name"),
            ('{"job_number": "ABCD-1234"}', "job-number"),
            ("project_id=sample-project-123", "cloud-project"),
            ("client name: Jane Smith", "real-name"),
            ("job number: ABCD-1234", "job-number"),
        ):
            with self.subTest(text=text):
                self.assertIn(code, {finding.code for finding in scan_text(text)})

    def test_recursive_scan_does_not_echo_private_dictionary_keys(self):
        private_key = "person@example.invalid"
        findings = scan_value({private_key: "safe"})
        rendered = "\n".join(finding.render() for finding in findings)
        self.assertIn("email-address", {finding.code for finding in findings})
        self.assertNotIn(private_key, rendered)


if __name__ == "__main__":
    unittest.main()
