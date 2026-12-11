# Agent Harness Demo

A single-file Python runtime for a local, OpenAI-compatible model. `workspace/agent_harness_demo.py` is the harness: a supervisor delegates tool work to a worker, keeps short-term conversation state and a small on-disk long-term memory, checkpoints the run, and stops high-risk tool calls until a person approves them.

The default endpoint is Ollama at `http://localhost:11434/v1` with model `qwen2.5:7b`. Weather lookups call `https://wttr.in`.

## Architecture

Everything below lives in `workspace/agent_harness_demo.py`.

### Supervisor–worker delegation

`AgentHarness` is the supervisor. Its tool whitelist is only `delegate` (`SUPERVISOR_TOOL_WHITELIST`). `make_delegation_packet` builds a packet with `action: "delegate"`, and `execute_worker_via_harness` is the boundary that runs lifecycle hooks and then `worker_execute_delegation`.

The worker has no long-term memory and no chat history. `WORKER_TOOL_WHITELIST` allows three tools:

- `read_workspace_file`
- `write_workspace_file`
- `get_weather_forecast` (`async_get_weather_forecast` talks to wttr.in; `get_weather_forecast` is the sync wrapper)

`sanitize_filename` confines file tools to `workspace/`. `validate_location` rejects empty city names and names that contain `;`, a literal `\n`, or a literal `\r`. Forecast `days` must be an integer from 1 to 7.

### Short-term and long-term memory

Short-term state is the `history` list on `AgentHarness`. Before a model call, `compact_history_for_model` keeps the last four history entries, drops repeated mid-history `read_workspace_file` calls, and truncates long tool results.

Long-term memory is the `LONG_TERM_MEMORIES` list. Import loads it through `load_ltm_from_disk` from `workspace/ltm.json`, or seeds that file from the in-code `MEMORIES` list (capacity `MAX_LTM_CAPACITY`, 10). `extract_factual_memory` and `ingest_memory` add facts. Retrieval is `_hybrid_retrieve_local` (keyword overlap plus a local hashed embedding, fused with reciprocal rank). `_hook_compact_and_inject_memory` inserts hits into the model context.

### Checkpoint resume

`save_state_checkpoint`, `load_state_checkpoint`, and `clear_state_checkpoint` read and write `workspace/state_checkpoint.json` (messages, step count, current plan, run status, pending approval id, session id, run id). `AgentHarness.load_checkpoint_if_requested` asks whether to resume. A graceful `exit` / `quit` clears the checkpoint. An interrupt or a run that is still `SUSPENDED_FOR_APPROVAL` keeps it.

### Plan–act–replan

`classify_turn_route` labels a turn (`delegate`, `model_answer`, `social`, `clarify`, and a few narrower routes). `make_initial_plan` records that route. In `AgentHarness.run`, a non-delegate route is answered by `answer_model_directly` or `execute_direct_response_plan`. A delegate route goes to `process_user_request`, which either calls a known file/weather path or asks the model for a JSON `delegate` / `final` action. `needs_replan_after_result` triggers a direct fallback when the tool path returns an error, placeholder, or mock marker.

`MAX_STEPS` (8) stops the interactive loop. `DOOM_REPEAT_LIMIT` (3) stops it when the same user line is submitted repeatedly.

### Lifecycle hooks

`AgentHarness.register_hook` / `emit_hook` support `pre_llm_call`, `post_llm_call`, `pre_tool_call`, and `post_tool_call`. Bootstrap registers:

- `pre_llm_call` → `_hook_compact_and_inject_memory`
- `post_llm_call` → `_hook_audit_llm_call`
- `pre_tool_call` → `_hook_require_approval_for_high_risk_tool`, then `_hook_audit_tool_call`
- `post_tool_call` → `_hook_audit_tool_call`

A failing `pre_tool_call` hook raises and does not run the tool. Audit lines are appended under `questions/YYYY-MM-DD.md`.

### Fail-closed human approval

`HIGH_RISK_WORKER_TOOLS` is `write_workspace_file`, `delete_workspace_file`, and `execute_system_command`. Only `write_workspace_file` is implemented and whitelisted. The other two names are still treated as high-risk if a packet names them.

`_hook_require_approval_for_high_risk_tool` writes a pending record through `ApprovalStore` (`workspace/approval_requests.json`), sets `run_status` to `SUSPENDED_FOR_APPROVAL`, saves a checkpoint, and raises `ApprovalRequiredInterrupt` before the worker runs. If no harness is active, `execute_worker_via_harness` refuses the same calls with `Fail-closed`.

Resume from the prompt with `approve <approval_id>` or `reject <approval_id> <reason>`, or call `resolveApproval`. Approval is bound to the current `session_id` and `run_id`.

## Project layout

```text
.
├── .env.example
├── .gitignore
├── LICENSE
├── README.md
├── requirements.txt
└── workspace/
    ├── agent_harness_demo.py
    ├── task_details.txt
    ├── workspace_task.txt
    └── tests/
        └── test_tools_validation.py
```

`task_details.txt` and `workspace_task.txt` are sample inputs for the file and weather paths. The harness also creates gitignored runtime files: `workspace/ltm.json`, `workspace/state_checkpoint.json`, `workspace/approval_requests.json`, optional `workspace/weather_report.txt`, and `questions/*.md`.

## Quick start

Python 3.10 or newer.

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

On Windows, activate with `.venv\Scripts\activate`.

Configuration is two environment variables, both optional. Defaults are `MODEL=qwen2.5:7b` and `BASE_URL=http://localhost:11434/v1`. Copy the example and edit it only if the local endpoint differs. The process loads `.env` from the repository root when that file exists, and does not override variables already set in the environment.

```bash
cp .env.example .env
```

The client is constructed with `api_key="ollama"`. That value is the local placeholder Ollama accepts. It is not loaded from the environment and it is not a credential.

Start the model server, then the shell:

```bash
ollama pull qwen2.5:7b
ollama serve
python workspace/agent_harness_demo.py
```

`AgentHarness.bootstrap` calls `models.list()` on `BASE_URL` and exits if that endpoint is unreachable. Leave the shell with `exit` or `quit`.

Prompts the router actually handles:

```text
你好，请问 1+1 等于几？另外告诉我什么是多智能体委派架构？
```

```text
请读取 workspace/task_details.txt，然后告诉我里面的核心结论。
```

```text
请先帮我查一下成都明天的天气预报，然后把天气结论写入到 workspace/weather_report.txt 文件里。
```

The third prompt writes a file, so the run suspends until `approve <approval_id>` or `reject <approval_id> <reason>`.

## Testing

The checks below do not start Ollama. Invalid `days` values return before any HTTP call.

```bash
python -m py_compile workspace/agent_harness_demo.py workspace/tests/test_tools_validation.py
python -m unittest discover -s workspace/tests -v
```

`unittest` imports `agent_harness_demo.py`. That import creates `workspace/ltm.json` when the file is missing. The file is gitignored.
