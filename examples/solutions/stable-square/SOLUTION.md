# The square of a stable matrix is stable

Authors: Registry demo
License: Apache-2.0
AI use: written with an AI assistant

## What is shown

The answer is yes, for square matrices of every size.

## Main idea

The system with matrix $A^2$ visits every second state of the system with matrix $A$. If the whole
trajectory tends to zero, so does every second state of it.

## Key steps

- `tendsto_even`: the states of $A$ at even times tend to zero.
- `solution`: rewrites $(A^2)^k$ as $A^{2k}$ and uses the previous step.

## Earlier work

This is elementary. Nothing here is new.

## Limitations

It is a demonstration of the submission format.
