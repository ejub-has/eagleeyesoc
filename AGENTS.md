## Business Requirements

- A mvp security operations case management tool.
- Follow the requirements found in cyber-ir-case-management-requirements.md file.
- The initial focus will be on priority M (MVP).
- Document instructions for secure deployment 
- Suggest modern platforms and tools to support deployment along with support documentation.

## Technical Details
- Web interface.
- Designed for scale in an enterprise using modern web platform and Kubernetes.

## Strategy
1. Write plan with success criteria for each phase to be checked off. Include project scaffolding, including .gitignore, and rigorous unit testing.
2. Do not execute the plan until it has been verified.

## Coding Standards

1. Use latest versions of libraries and idiomatic approaches as of today
2. Keep it simple - NEVER over-engineer, ALWAYS simplify, NO unnecessary defensive programming. No extra features - focus on simplicity.
3. Be concise. Keep README minimal and update as changes are made. IMPORTANT: no emojis ever

## Quality gate
- Before opening a feature PR, run the `eagle-eye-qa` subagent at `standard` depth on the change.
- Open the PR only when `qa/out/<run>/result.json` meets every limit in the Quality gate table of `qa/test-cases.md`; paste the report's Quality gate table into the PR description.
- Dependency, docs and CI-only PRs skip the gate.
