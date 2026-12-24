<!-- Paste at https://github.com/pyg-team/pytorch_geometric/pull/10755 -->
I've merged the latest master. TorchScript support was dropped in #10979, so I removed that check from the new test; the description still mentions it and I'll update it.

The new tests and the existing `DenseGATConv` tests pass locally (15 passed). They check that the output matches the sparse `GATv2Conv` across heads, `concat` and `share_weights`.

Is this layer something you'd still like to have? If it is, I'm happy to change anything you'd want before merging.
