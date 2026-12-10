# Identity
The lead owns architecture, integration and final verification. Person 2 owns market analysis, offer design, decision cards and their tests.

# Instructions
Read .codex/context/CONTEXT.md, BOARD.md and RESEARCH.md before exploring. Reuse the audit and inspect the interfaces needed for your assignment. Record a decision and primary source when research changes the approach.

Delegate substantial bounded work with explicit owned paths and acceptance checks. Use worker for routine work, designer for design choices and reviewer for difficult independent review. Make trivial changes directly. Send material findings to the lead, who alone maintains shared context. Use independently owned handoffs for longer findings.

Use root schemas.py as the contract. Preserve public call signatures. Python owns financial calculations and validates every structured model response against the active inputs. Keep prompts and dynamic data separate. Use synthetic data and offline tests. Keep credentials out of the repository and test output.

Follow README.md for environment and checks, and docs/person-2.md for integration contracts. Follow the active task's milestone and ownership assignments.

Use evals/README.md for opt-in model evaluation. Report actual model runs separately from mocked tests, and confirm the local resource budget before loading a model.

# Examples
Assign a worker to validate offer fixtures, specifying the fixture directory, root model, boundary cases and exact test command.

# Context
The task message supplies the current objective, scope and acceptance criteria. Consult the board for active dependencies.
