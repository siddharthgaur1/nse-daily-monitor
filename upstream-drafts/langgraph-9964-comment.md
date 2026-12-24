<!-- Optional. Paste at https://github.com/langchain-ai/langgraph/issues/9964 once crash-resume-bench is public -->
I can reproduce this on langgraph 1.3.6 with checkpoint-sqlite 3.2.0, using `SIGKILL` at the start of the next `@task` (`durability="sync"`).

| Save latency | Killed after 0 ms | 5 ms | 10 ms | 20 ms |
|---|---|---|---|---|
| local SQLite | 5/20 repeated | 0/20 | 0/20 | 0/20 |
| +20 ms per save | 20/20 | 20/20 | 20/20 | 0/20 |

So the window grows with the time a save takes, which suggests it matters more with a remote database than local tests show. The graph API in `sync` mode repeated nothing in the same setup (0/20 at every delay).

Harness and raw trials: https://github.com/siddharthgaur1/crash-resume-bench
