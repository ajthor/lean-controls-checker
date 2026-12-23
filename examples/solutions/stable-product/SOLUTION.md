---
title: The product of two stable matrices need not be stable
authors: Registry demo
license: Apache-2.0
ai-use: Written with an AI assistant
---

The answer is no. Two stable 2×2 matrices can have an unstable product.

Take $A = \begin{pmatrix} 0 & 2 \\ 0 & 0 \end{pmatrix}$ and
$B = \begin{pmatrix} 0 & 0 \\ 2 & 0 \end{pmatrix}$. Both square to zero, so every trajectory
reaches zero after two steps. Their product is $\begin{pmatrix} 4 & 0 \\ 0 & 0 \end{pmatrix}$,
which multiplies the first coordinate by 4 at every step.

This is a standard textbook example. Nothing here is new.
