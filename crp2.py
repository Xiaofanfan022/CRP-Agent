"""Local launcher. Only this process sees the extra LangGraph packages."""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / ".venv" / "crp-v2"))
os.environ["LANGSMITH_TRACING"] = os.environ["LANGCHAIN_TRACING_V2"] = "false"
if __name__ == "__main__":
    if sys.argv[1:] == ["test"]:
        import unittest
        unittest.main(module="crp_agent.agent_v2.test_agent", argv=[sys.argv[0]], verbosity=2)
    from crp_agent.agent_v2.runner import main
    raise SystemExit(main())
