"""The workspace brain (inspired by Hermes Agent's memory / skills / learning loop, rebuilt on the Aentazo harness).

    models.py    BrainMemory, BrainSkill (+ versions), ChatSession, ChatMessage
    memory.py    bounded, scanned, approval-gated memories per scope + the prompt snapshot
    skills.py    reusable procedures: create / view / patch (versioned) / restore / archive; attached to agents
    chat.py      the chat agent: a budgeted JSON action loop over workspace tools (memory, skills, runs, data, web)
    learning.py  the learning loop after runs and human decisions (job type "brain_learn")

Kept import-light on purpose: import the submodule you need."""
