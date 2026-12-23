import Problem
import Solution.Subsequence

theorem solution : CTRL0002.Problem := by
  intro n A h x
  simpa only [← pow_mul] using tendsto_even h x
