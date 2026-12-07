import base64
import unittest

from nexus_handoff_kit.scanner import scan_text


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


if __name__ == "__main__":
    unittest.main()
