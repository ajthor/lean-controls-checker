import Problem
import Solution.Subsequence

/-- The powers of the square are the even powers of the matrix. -/
theorem solution : CTRL0002.Problem := by
  intro n A h x
  simpa only [← pow_mul] using tendsto_even h x
