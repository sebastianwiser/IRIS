"""IRIS: shared workflow for photo-to-inventory applications.

An AI proposes structured records from photos, receipts and chat; a person
confirms every change before it is saved. Applications supply the domain:
prompts, schemas, tools, handlers and permissions.

- proposals: propose / confirm engine (storage, transaction, conflict check, apply once)
- agent: run an application's agent with activity hooks and tracing off
- activity: the observed agent and tool event log
- llm: OpenAI Responses API calls and JSON parsing
- image: photo validation and orientation
"""
