# Project Context

- Read PROJECT_CONTEXT.md before starting substantial work.
- This project is a Streamlit-based CCU MBA admissions chatbot.
- Preserve the original Git history.
- Distinguish historical implementations from newly added features.

# Engineering Principles

- Prioritize functionality, simplicity, and maintainability.
- Avoid unnecessary dependencies and large-scale refactoring.
- Preserve the existing Streamlit UI unless instructed otherwise.
- Keep knowledge retrieval, LLM integration, and UI logic reasonably separated.
- Explain significant technical decisions in Traditional Chinese.

# Security

- Never hardcode, disclose, or commit API keys.
- Use environment variables or Streamlit Secrets.
- Exclude secrets and virtual environments from Git.
- Never expose sensitive exception details to end users.

# Testing

- Test modified functionality before reporting completion.
- Clearly distinguish verified results from assumptions.
- Never report unexecuted tests as passed.

# Git Workflow

- Work on the rag-upgrade development branch.
- Do not overwrite unrelated user changes.
- Do not commit, push, merge, reset, or deploy without explicit permission.

# Communication

- Explain the purpose of major changes and their limitations.
- Provide file paths and relevant functions in implementation summaries.
- Keep explanations accessible to a developer with basic Python knowledge.
