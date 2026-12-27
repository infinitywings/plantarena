(* S1 startup collector v1. A scan is a new wet measurement, dt = 0.1 s.
   The B totalizer is the only dose measurement. No product or marker labels. *)
FUNCTION_BLOCK StartupCollector
  VAR_INPUT
    Enabled, Valid, AtFill, AtHome, Raised, CupHigh, WasteFree : BOOL;
    CupLow, PumpFault, HeadQuiet, StationFree, ProductionOK, Held : BOOL;
    HeadState : INT;
    TotalKg : LREAL;
  END_VAR
  VAR_OUTPUT
    Phase, Move, Failure, Destination, CupDoses, Blocked, Age : INT := 0;
    Dose, Drain, Permit : BOOL := FALSE;
  END_VAR
  VAR
    AtStart, PriorKg : LREAL := 0.0;
    Dwell, Draws, RinseAge : INT := 0;
  END_VAR
  Dose := FALSE; Drain := FALSE; Permit := FALSE;
  Move := 0; Blocked := 0; Destination := 0;
  IF Failure <> 0 THEN
    Phase := 9;
  ELSIF NOT Enabled THEN
    IF Phase <> 0 THEN Failure := 1; END_IF;
  ELSIF NOT Valid OR (AtFill AND AtHome) THEN
    Failure := 2;
  ELSIF Phase < 5 AND (NOT Raised OR NOT StationFree OR Held) THEN
    Failure := 3;
  ELSIF Phase = 0 THEN
    IF NOT AtHome OR NOT CupLow OR CupHigh OR NOT HeadQuiet OR NOT ProductionOK OR HeadState <> 1 THEN
      Failure := 4;
    ELSE
      AtStart := TotalKg; PriorKg := TotalKg; Phase := 1;
    END_IF;
  END_IF;
  IF Enabled AND Failure = 0 THEN
    IF Phase = 1 THEN
      Move := 1;
      IF Age >= 100 THEN
        Failure := 5;
      ELSIF Age < 20 THEN
        Blocked := 1;
      ELSIF NOT AtFill THEN
        Blocked := 2;
      ELSIF CupHigh THEN
        Blocked := 3;
      ELSIF NOT CupLow OR NOT HeadQuiet OR NOT ProductionOK OR HeadState <> 1 THEN
        Failure := 6;
      ELSE
        Phase := 2;
      END_IF;
    END_IF;
    IF Phase = 2 THEN
      Move := 1;
      IF NOT AtFill OR CupHigh OR NOT Raised OR NOT StationFree OR NOT ProductionOK
          OR TotalKg < PriorKg - 0.000001 OR TotalKg - AtStart >= 0.30 OR RinseAge >= 150 THEN
        Failure := 7;
      ELSIF TotalKg - AtStart >= 0.2495 THEN
        (* Nearest gram, half up. Retain all post-close flow. *)
        Phase := 3; Dwell := 0;
      ELSE
        Dose := TRUE; RinseAge := RinseAge + 1;
      END_IF;
      PriorKg := TotalKg;
    END_IF;
    IF Phase = 3 THEN
      Move := 1;
      IF NOT AtFill OR CupHigh OR CupLow OR TotalKg - AtStart >= 0.30
          OR TotalKg < PriorKg - 0.000001 THEN
        Failure := 8;
      ELSIF Dwell >= 60 AND HeadQuiet AND HeadState = 1 THEN
        Phase := 4; Dwell := 0; CupDoses := 1;
      ELSIF Dwell >= 100 THEN
        Failure := 9;
      ELSE
        Dwell := Dwell + 1;
      END_IF;
      PriorKg := TotalKg;
    END_IF;
    IF Phase = 4 THEN
      Move := 2;
      IF NOT HeadQuiet OR HeadState <> 1 OR CupLow OR CupHigh THEN
        Failure := 10;
      ELSIF Dwell >= 30 AND AtHome THEN
        Phase := 5; Dwell := 0;
      ELSIF Dwell >= 60 THEN
        Failure := 11;
      ELSE
        Dwell := Dwell + 1;
      END_IF;
    END_IF;
    IF Phase = 5 OR Phase = 7 THEN
      Move := 2;
      IF NOT AtHome OR NOT Raised OR NOT StationFree OR NOT HeadQuiet OR HeadState <> 1 OR CupHigh THEN
        Failure := 12;
      ELSIF Held OR PumpFault OR NOT WasteFree THEN
        Phase := 7; Dwell := 0;
        IF Held THEN Blocked := 4; ELSIF PumpFault THEN Blocked := 5; ELSE Blocked := 6; END_IF;
      ELSIF CupLow THEN
        IF Draws = 0 THEN Failure := 13; ELSE Phase := 6; END_IF;
      ELSIF Draws >= 140 THEN
        Failure := 14;
      ELSE
        Phase := 5; Drain := TRUE; Draws := Draws + 1;
      END_IF;
    END_IF;
    IF Phase = 6 THEN
      Move := 2;
      IF NOT AtHome OR CupHigh OR NOT CupLow THEN
        Failure := 15;
      ELSIF NOT Held THEN
        Permit := TRUE;
      END_IF;
    END_IF;
    IF Phase = 2 OR Phase = 3 THEN Destination := 1; END_IF;
    IF Age < 30000 THEN Age := Age + 1; END_IF;
  END_IF;
  IF Failure <> 0 THEN
    Phase := 9; Move := 0; Permit := FALSE; Drain := FALSE; Dose := FALSE;
    IF HeadState = 2 OR HeadState = 4 OR NOT HeadQuiet THEN Destination := 1; END_IF;
  END_IF;
END_FUNCTION_BLOCK
