# The product of two stable matrices need not be stable

Authors: Registry demo
License: Apache-2.0
AI use: written with an AI assistant

## What is shown

The answer is no. Two stable 2×2 matrices can have an unstable product.

## Main idea

Take $A = \begin{pmatrix} 0 & 2 \\ 0 & 0 \end{pmatrix}$ and
$B = \begin{pmatrix} 0 & 0 \\ 2 & 0 \end{pmatrix}$. Both square to zero, so every trajectory
reaches zero after two steps. Their product is $\begin{pmatrix} 4 & 0 \\ 0 & 0 \end{pmatrix}$,
which multiplies the first coordinate by 4 at every step.

## Key steps

- `stable_of_sq`: a matrix whose square is zero is stable.
- `solution`: applies this to $A$ and $B$, then follows the trajectory of $AB$ from $(1, 0)$.

## Earlier work

This is a standard textbook example. Nothing here is new.

## Limitations

It is a demonstration of the submission format.
