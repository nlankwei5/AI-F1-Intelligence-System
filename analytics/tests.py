"""The LLM provider layer: selection by settings, and fallbacks. No network calls."""

from django.test import SimpleTestCase, TestCase

from analytics import llm, services
from engine.models import Session


class FakeProvider(llm.Provider):
    name = "fake"
    default_model = "fake-1"
    needs_key = False
    reply = "Stay out: track position is worth more than fresh tyres here."
    fail = False

    def complete(self, system, user, max_tokens=350):
        if self.fail:
            raise ConnectionError("provider down")
        assert "Use only the numbers in the context" in system
        return self.reply


llm.register(FakeProvider)


class ProviderSelectionTests(SimpleTestCase):
    def test_none_by_default_in_tests(self):
        provider = llm.get_provider()
        self.assertIsInstance(provider, llm.NoProvider)
        self.assertFalse(provider.available)

    def test_each_provider_and_its_requirements(self):
        groq = "https://api.groq.com/openai/v1"
        cases = [
            # provider, key, base_url, model, available
            ("openai", "sk-x", None, None, True),               # default model gpt-4o-mini
            ("openai", None, None, None, False),                # needs a key
            ("anthropic", "sk-ant-x", None, None, True),
            ("anthropic", None, None, None, False),
            ("ollama", None, None, None, True),                 # local: no key, default URL and model
            ("openai-compatible", "k", None, "llama-3.3-70b", False),  # needs a base URL
            ("openai-compatible", "k", groq, None, False),      # needs a model: no universal default
            ("openai-compatible", "k", groq, "llama-3.3-70b", True),
        ]
        for name, key, url, model, ok in cases:
            with self.subTest(name=name, key=key, url=url, model=model), \
                    self.settings(LLM_PROVIDER=name, LLM_API_KEY=key, LLM_BASE_URL=url, LLM_MODEL=model):
                provider = llm.get_provider()
                self.assertEqual(provider.name, name)
                self.assertEqual(provider.available, ok)

    def test_model_override_and_label(self):
        with self.settings(LLM_PROVIDER="anthropic", LLM_API_KEY="k", LLM_MODEL="claude-sonnet-5-5"):
            self.assertEqual(llm.get_provider().label, "anthropic:claude-sonnet-5-5")

    def test_unknown_provider_falls_back_to_none(self):
        with self.settings(LLM_PROVIDER="nope"), self.assertLogs("analytics.llm", "WARNING"):
            self.assertIsInstance(llm.get_provider(), llm.NoProvider)

    def test_provider_name_is_case_insensitive(self):
        with self.settings(LLM_PROVIDER="Ollama"):
            self.assertIsInstance(llm.get_provider(), llm.OllamaProvider)


class AnswerTests(TestCase):
    def setUp(self):
        self.session = Session.objects.create(domain="f1", config={}, snapshot={"lap": 10, "total_laps": 57})
        FakeProvider.fail = False

    def test_uses_the_configured_provider(self):
        with self.settings(LLM_PROVIDER="fake"):
            text, status, model = services.answer(self.session, "Should we pit?")
        self.assertEqual((text, status, model), (FakeProvider.reply, "complete", "fake:fake-1"))

    def test_falls_back_when_the_provider_fails(self):
        FakeProvider.fail = True
        with self.settings(LLM_PROVIDER="fake"), self.assertLogs("analytics.services", "WARNING"):
            text, status, model = services.answer(self.session, "Should we pit?")
        self.assertEqual((status, model), ("fallback", "template"))
        self.assertIn("Lap 10/57", text)
        self.assertIn("ConnectionError", text)

    def test_template_without_a_provider(self):
        text, status, model = services.answer(self.session, "Should we pit?")
        self.assertEqual((status, model), ("fallback", "template"))
        self.assertIn("LLM_PROVIDER", text)
