# crash-resume-bench

**If an AI agent is killed halfway and resumed, does it charge the card twice?**

This benchmark starts a small agent that sends an email, charges a card and books a ticket. It kills
the process with `SIGKILL` at a chosen moment around the card charge, starts it again, lets the framework
resume, and counts what happened to the outside world.

It runs on a laptop CPU with no API key. The model's replies are scripted; the frameworks, their
databases, the processes and the kills are real.

## What I found

1. **Every setup charged twice when killed inside the tool, after the charge.** The framework cannot know the
   charge happened, so no checkpoint can prevent this. Only an idempotency key did.
2. **"Resumable" covers very different behaviour.** Killed at the instant the framework moved on to the next step,
   LangGraph's graph API in `sync` mode, Burr, and Pydantic AI with DBOS step tools repeated nothing.
   LangGraph's `async` and `exit` modes, and Pydantic AI with plain tools, repeated the charge every time.
3. **LangGraph's functional API can repeat a finished task even with `durability="sync"`.** With 20 ms saves it did
   so in 20 of 20 runs when killed up to 10 ms after the next model call began. This is already reported upstream
   as [langgraph #9964](https://github.com/langchain-ai/langgraph/issues/9964).
4. **The model's tool-call id is a weak idempotency key.** It only works if the model's reply was itself saved. If
   the run starts over, the model issues a new id and the charge goes through again. An id from your own data
   (order number plus action) stopped every duplicate here.

No run lost an action or failed to finish.

## Results

Each cell is *runs that repeated a side effect / runs killed*. Without idempotency keys:

| Setup | `before_call` | `after_call` | `after_save` | `next_step` |
| --- | --- | --- | --- | --- |
| `restart` | 20/20 | 20/20 (up to 2 actions) | n/a | 20/20 (up to 2 actions) |
| `langgraph-exit` | 20/20 | 20/20 (up to 2 actions) | 0/20 | 20/20 (up to 2 actions) |
| `langgraph-async` | 0/20 | 20/20 | 1/20 | 20/20 |
| `langgraph-sync` | 0/20 | 20/20 | 0/20 | 0/20 |
| `langgraph-functional-sync` | 0/20 | 20/20 | 0/20 | 4/20 |
| `pydantic-ai-dbos-plain-tools` | 20/20 | 20/20 (up to 2 actions) | n/a | 20/20 (up to 2 actions) |
| `pydantic-ai-dbos-step-tools` | 0/20 | 20/20 | 0/20 | 0/20 |
| `burr` | 0/20 | 20/20 | 0/20 | 0/20 |

| Crash point | When the process dies |
|---|---|
| `before_call` | The tool was asked to run; the charge has not happened |
| `after_call` | The charge happened; the tool has not returned |
| `after_save` | The framework's store has just committed the tool's result |
| `next_step` | The framework has moved on and is calling the model again |

`n/a`: that setup never saves a tool result, so the moment does not exist. `restart` is a baseline with no
checkpoint. `langgraph-exit` saves only when the run ends, so its `after_save` kill lands after all the work is done.
"Up to 2 actions" means the already finished email was sent again too.

The single `langgraph-async` repeat at `after_save` is one run in 20. A likely cause is that the tool result was
saved before the checkpoint it belongs to; I have not confirmed that.

### Idempotency keys

| Setup | no key | key = tool-call id | key = business id |
| --- | --- | --- | --- |
| `restart` | 60/60 (up to 2 actions) | 60/60 (up to 2 actions) | 0/60 |
| `langgraph-exit` | 60/80 (up to 2 actions) | 60/80 (up to 2 actions) | 0/80 |
| `langgraph-async` | 41/80 | 0/80 | 0/80 |
| `langgraph-sync` | 20/80 | 0/80 | 0/80 |
| `langgraph-functional-sync` | 24/80 | 0/80 | 0/80 |
| `pydantic-ai-dbos-plain-tools` | 60/60 (up to 2 actions) | 0/60 | 0/60 |
| `pydantic-ai-dbos-step-tools` | 20/80 | 0/80 | 0/80 |
| `burr` | 20/80 | 0/80 | 0/80 |

All crash points pooled. "Business id" is a run id plus the action name.

### How long the dangerous window stays open

`next_step` kills the process as the next model call starts. Real model calls take longer than that, so what matters
is how long a finished result stays unsaved.

![Share of LangGraph runs that repeated a side effect, by crash delay, for local SQLite and for saves slowed by 20 ms](docs/save-window.png)

On local SQLite the window closes within 1 ms:

| Setup | 0 ms | 1 ms | 2 ms | 5 ms | 10 ms | 20 ms | 50 ms |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `langgraph-async` at `next_step` | 20/20 | 0/20 | 0/20 | 0/20 | 0/20 | 0/20 | 0/20 |
| `langgraph-sync` at `next_step` | 0/20 | 0/20 | 0/20 | 0/20 | 0/20 | 0/20 | 0/20 |
| `langgraph-functional-sync` at `next_step` | 5/20 | 0/20 | 0/20 | 0/20 | 0/20 | 0/20 | 0/20 |

With 20 ms added to every save, standing in for a database across a network:

| Setup | 0 ms | 5 ms | 10 ms | 20 ms | 50 ms | 100 ms |
| --- | --- | --- | --- | --- | --- | --- |
| `langgraph-async` at `next_step` | 20/20 (up to 2 actions) | 20/20 (up to 2 actions) | 20/20 (up to 2 actions) | 20/20 (up to 2 actions) | 20/20 (up to 2 actions) | 0/20 |
| `langgraph-sync` at `next_step` | 0/20 | 0/20 | 0/20 | 0/20 | 0/20 | 0/20 |
| `langgraph-functional-sync` at `next_step` | 20/20 (up to 2 actions) | 20/20 (up to 2 actions) | 20/20 (up to 2 actions) | 0/20 | 0/20 | 0/20 |

The scripted model answers instantly, so `async` saves queue up behind each other. With a slow real model the queue
would be shorter, and the `async` window with it.

## Choosing a setup

- Give every side effect an idempotency key from your own data. It is the only thing here that worked everywhere.
- In LangGraph, use the graph API with `durability="sync"` when a repeated step is expensive.
- In Pydantic AI on DBOS, put `@DBOS.step` on tools that have side effects. Model calls are saved for you; plain
  function tools are not.

`async`, `exit` and plain tools are not bugs. LangGraph documents what each mode saves and when. The point is to
know what your choice costs.

## Run it

```bash
git clone https://github.com/siddharthgaur1/crash-resume-bench && cd crash-resume-bench
pip install -e ".[all]"
crashbench run --adapters langgraph-sync burr --trials 3      # under a minute
```

Reproduce everything above (about 40 minutes on 4 cores):

```bash
crashbench run --keys none call_id business --trials 20 --jobs 3 --out results/main.json
LG="langgraph-async langgraph-sync langgraph-functional-sync"
crashbench run --adapters $LG --points next_step --delays-ms 0 1 2 5 10 20 50 --trials 20 --out results/delay.json
crashbench run --adapters $LG --points next_step --delays-ms 0 5 10 20 50 100 --save-latency-ms 20 \
  --trials 20 --jobs 3 --out results/delay-slow-store.json
crashbench report results/main.json
```

Every trial is saved in [`results/`](results), and a test fails if a table in this README differs from them.

**Add a framework:** write one module in `crashbench/adapters/` with a `run(session, state_dir)` function that
starts or resumes, and register it in `adapters/__init__.py`.

## Limits

- One agent, three sequential tools, one crash and one resume. No parallel tools, retries or repeated crashes.
- Every store is SQLite on local disk. Postgres savers may differ.
- `SIGKILL` ends the process, not the machine. Power loss is not tested.
- The exact counts in the timing-sensitive cells depend on the hardware. 20 runs shows a repeat is possible or
  common, not its precise rate; 0 of 20 does not prove it never happens.
- The scripted model always asks for the same action after a resume. A real model might not, and then a business key
  built from its arguments could differ.
- Versions: LangGraph 1.3.6, Pydantic AI 2.84.0, DBOS 3.9.0, Burr 0.42.0, Python 3.12.

## Related work

- LangGraph issues [#8039](https://github.com/langchain-ai/langgraph/issues/8039) and
  [#9964](https://github.com/langchain-ai/langgraph/issues/9964) reported save-order races first, with their own
  reproductions.
- [agent-recovery-runtime](https://github.com/balasaikunapareddi/agent-recovery-runtime) kills workers to test its
  own runtime against baselines.
- [IdempotencyBench](https://github.com/gssanjana4/idempotencybench) measures duplicates caused by retries, not
  process death.
- [arXiv 2603.20625](https://arxiv.org/abs/2603.20625) and [arXiv 2609.29095](https://arxiv.org/abs/2609.29095) look
  at duplicate side effects in agents. I have only seen summaries of these two.

## License

MIT
