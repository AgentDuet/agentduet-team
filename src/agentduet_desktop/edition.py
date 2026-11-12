"""AgentDuet Team identity and the denylist enforced by tests and bundle audits."""
TEAM = "team"

AI_MODULES = ('transcribe', 'live', 'brief', 'suggest', 'assistant', 'decider', 'recall', 'tools', 'web_ai', 'ingest', 'slot', 'search', 'litert', 'vocab', 'init', 'llm', 'models', 'machine', 'speed', 'budget', 'gate', 'jobs', 'prompts', 'brain', 'secretary_tools', 'secretary_mcp', 'voice', 'canvas', 'capabilities', 'policy', 'wasm_host', 'toolstore', 'asker_actions', 'memory', 'people', 'permissions', 'folder_index', 'schedule', 'identity', 'digest', 'notify', 'run_sim', 'hosts')

AI_LIBRARIES = ('llama_cpp', 'onnxruntime', 'tokenizers', 'pywhispercpp', 'faster_whisper', 'ctranslate2', 'huggingface_hub', 'google.genai', 'anthropic', 'openai', 'agentduet_adapters', 'mcp', 'wasmtime', 'litert_lm')

AI_DATA = ('prompts/**/*', 'examples/**/*', 'wasm/**/*', 'templates/**/*', '*.html', 'legal/terms.md', 'legal/privacy.md')

def name() -> str:
    return TEAM


def ai() -> bool:
    return False


def calls() -> bool:
    return True


def home_name() -> str:
    return ".agentduet-team"


def port() -> int:
    return 0
