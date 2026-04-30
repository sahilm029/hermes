class CacheThresholdPID:
    """
    PID Controller for Semantic Cache Threshold Adaptation.
    
    PID stands for Proportional + Integral + Derivative control.
    It is the classical algorithm used in thermostats, aircraft autopilots, 
    and industrial processes to maintain a system state at a target value despite disturbances.
    
    Here, the PID controller is applied to LLM cache threshold adaptation — a novel application.
    - System State: Cache hit rate.
    - Target: A specified hit rate (e.g., 0.60 or 60%).
    - Disturbances: Changes in user traffic patterns (e.g., a sudden influx of novel queries).
    - Correction: Adjusting the semantic similarity threshold. 
        - Lower threshold = looser matching = more hits (higher cost efficiency, slightly lower quality).
        - Higher threshold = stricter matching = fewer hits (tighter quality constraints, higher cost).
    """

    def __init__(self, target_hit_rate: float = 0.60):
        """
        Initializes the PID parameters and boundaries.
        """
        # Target hit rate we want to seamlessly maintain
        self.target = target_hit_rate
        
        # PID Tuning Gains
        self.kp = 0.05  # Proportional gain
        self.ki = 0.01  # Integral gain
        self.kd = 0.02  # Derivative gain
        
        # Internal State Variables
        self.integral = 0.0
        self.prev_error = 0.0
        
        # Output bounds and initial execution state
        self.threshold = 0.85
        self.min_threshold = 0.70
        self.max_threshold = 0.95

    def update(self, current_hit_rate: float, dt: float) -> float:
        """
        Updates the PID controller based on the current hit rate and calculates the new threshold.
        
        Args:
            current_hit_rate: The observed cache hit rate over the last time window or batch.
            dt: Delta time (or step size) passed since the last update round.
            
        Returns:
            float: The newly clamped semantic cache threshold.
        """
        # Error: The difference between where we want to be and where we currently are.
        # Example: Target is 0.6, Hit Rate is 0.4 -> Error is 0.2 (Positive).
        error = self.target - current_hit_rate
        
        # -- Proportional (P) Term --
        # Plain English: "How far are we from the target right now?"
        # Provides an immediate push proportional to the current error size.
        p_term = self.kp * error
        
        # -- Integral (I) Term --
        # Plain English: "How long have we been away from the target?"
        # Solves persistent bias. If we're consistently slightly off target, this builds up 
        # momentum over time to eventually nudge the system back into line.
        self.integral += error * dt
        i_term = self.ki * self.integral
        
        # -- Derivative (D) Term --
        # Plain English: "How fast is the error changing?"
        # Anticipates future error by looking at the trajectory/rate of change. 
        # Dampens the system to prevent overshooting the target as it rapidly zeroes in.
        derivative = (error - self.prev_error) / dt if dt > 0 else 0.0
        d_term = self.kd * derivative
        
        # Total adjustment factor combining all three analytical terms.
        adjustment = p_term + i_term + d_term
        
        # Update Threshold
        # Critical Logic: If error is positive (hit rate too low), `adjustment` is positive.
        # Since we want to INCREASE the hit rate, we must LOWER the threshold to allow looser matches.
        # Hence, we subtract the adjustment from the threshold.
        new_threshold = self.threshold - adjustment
        
        # Clip the threshold strictly within safe operational boundaries to prevent
        # absurdly strict matching or dangerous auto-approving hallucinations.
        self.threshold = max(self.min_threshold, min(self.max_threshold, new_threshold))
        
        # Cache current error state for the next D-term calculation update
        self.prev_error = error
        
        return self.threshold

    def get_threshold(self) -> float:
        """
        Returns the currently active threshold value.
        """
        return self.threshold

    def reset(self) -> None:
        """
        Resets the accumulated integral and derivative history, but explicitly preserves 
        the current threshold structure. Extremely useful to trigger if a massive, 
        erratic traffic disruption randomly occurs and previous historical momentum is invalid.
        """
        self.integral = 0.0
        self.prev_error = 0.0

    def stats(self) -> dict:
        """
        Returns snapshot diagnostics metrics tracking the internal PID execution state.
        Will be rendered within the internal Dashboard metrics later.
        """
        return {
            "current_threshold": self.threshold,
            "target_hit_rate": self.target,
            "integral": self.integral,
            "last_error": self.prev_error
        }
