# ORBIT V0.7 - Unified Workspace UI/UX

Base: review/orbit-ui-staging at 19719a114ecb74c9d8ea14d00a41e1c6678a8a0d.
Scope: staging only. Preserve backend API, version/digest checks, 12 departments/24 agents, explicit human gates. Demo provider; no GitHub delivery writes or production release.

| Milestone | Implementation in this candidate | Remaining acceptance |
|---|---|---|
| 0.7.1 Foundation | shared navigation, responsive styling, persistent project context on Access, V0.7 DEV label | desktop/mobile browser visual regression and project switching |
| 0.7.2 Unified Workflow | backend checkpoint CTA, structured PRD and planning document editors, read-only human-readable evidence | complete editor round trips for WBS/schedule/adoption; explicit workflow transition UAT; Kanban/Gantt |
| 0.7.3 AI Collaboration | preserve all role and coding views; fix non-finite projection and hidden canvas; keep A/B evidence | office 3D open/close/resize browser test; compare agent candidates and review documents |
| 0.7.4 Operations | shared shell/legibility, no inference changes | visual and empty/error state audit; cost/monitoring UX refinements |
| 0.7.5 Release Candidate | JS checks and offline API smoke tests | authenticated Cloud Browser UAT, regression suite, acceptance signoff; no release without evidence |

This is an incremental development candidate, not an accepted V0.7 release.
Existing backend state remains authoritative. UI never grants execution or release permissions. No data schema migration.
