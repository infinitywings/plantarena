(* S1 startup collector v3. A scan is a new wet measurement, dt = 0.1 s.
   Separate inputs: head totalizer, net vessel weight and suction meter.
   CupG and DrawG are rounded grams. No marker or evaluator value. *)
FUNCTION_BLOCK StartupCollector
  VAR_INPUT
    Enabled, Valid, AtFill, AtHome, Raised, CupHigh, WasteFree : BOOL;
    CupLow, PumpFault, HeadQuiet, StationFree, ProductionOK, Held : BOOL;
    HeadState : INT;
    TotalKg : LREAL;
    CupG, DrawG : UINT;
  END_VAR
  VAR_OUTPUT
    Phase, Move, Failure, Destination, CupDoses, Blocked, Age : INT := 0;
    Dose, Drain, Permit : BOOL := FALSE;
  END_VAR
  VAR
    AtStart, PriorKg : LREAL := 0.0;
    Dwell, Draws, RinseAge : INT := 0;
    PrevDraw : UINT := 0;
    PrevDrain : BOOL := FALSE;
    HeldKg, PredictedG, CupReading, DrawReading : LREAL := 0.0;
  END_VAR
  Dose := FALSE; Drain := FALSE; Permit := FALSE;
  Move := 0; Blocked := 0; Destination := 0;
  IF Failure <> 0 THEN
    Phase := 9;
  ELSIF NOT Enabled THEN
    IF Phase <> 0 THEN Failure := 1; END_IF;
  ELSIF NOT Valid OR (AtFill AND AtHome) THEN
    Failure := 2;
  ELSIF Phase < 5 AND (NOT Raised OR NOT StationFree) THEN
    Failure := 3;
  ELSIF Phase = 0 THEN
    IF Held AND AtHome AND CupLow AND NOT CupHigh AND HeadQuiet AND HeadState = 1 THEN
      (* Do not begin a new operation on a held admission. *)
      Blocked := 4;
    ELSIF NOT AtHome OR NOT CupLow OR CupHigh OR NOT HeadQuiet OR NOT ProductionOK OR HeadState <> 1 THEN
      Failure := 4;
    ELSE
      AtStart := TotalKg; PriorKg := TotalKg; Phase := 1;
    END_IF;
  END_IF;
  IF Enabled AND Failure = 0 THEN
    CupReading := INT_TO_LREAL(UINT_TO_INT(CupG));
    DrawReading := INT_TO_LREAL(UINT_TO_INT(DrawG));
    IF CupG > 350 OR DrawG > 350 OR TotalKg < AtStart - 0.000001 THEN
      Failure := 17;
    ELSIF Phase = 1 AND (CupG <> 0 OR DrawG <> 0 OR ABS(TotalKg - AtStart) > 0.000001) THEN
      Failure := 18;
    ELSIF (Phase = 2 OR Phase = 3) AND
          (DrawG <> 0 OR ABS(CupReading - 1000.0 * (TotalKg - AtStart)) > 0.51) THEN
      Failure := 19;
    ELSIF Phase = 4 OR Phase = 5 OR Phase = 7 OR Phase = 6 THEN
      (* Freeze the settled head meter during retraction and drain only.
         Phase 6 can admit a separate production dose at this head. *)
      PredictedG := 2.5 * INT_TO_LREAL(Draws);
      IF PredictedG > 1000.0 * HeldKg - 20.0 THEN PredictedG := 1000.0 * HeldKg - 20.0; END_IF;
      IF Phase <> 6 AND ABS(TotalKg - AtStart - HeldKg) > 0.000001 THEN
        Failure := 20;
      ELSIF ABS(CupReading + DrawReading - 1000.0 * HeldKg) > 1.01 OR
            ABS(DrawReading - PredictedG) > 0.51 OR
            ABS(CupReading - (1000.0 * HeldKg - PredictedG)) > 0.51 THEN
        Failure := 21;
      ELSIF DrawG < PrevDraw OR (NOT PrevDrain AND DrawG <> PrevDraw) THEN
        Failure := 22;
      ELSIF CupLow AND (CupG <> 20 OR Draws = 0 OR
            2.5 * INT_TO_LREAL(Draws) + 0.00001 < 1000.0 * HeldKg - 20.0) THEN
        Failure := 23;
      ELSIF NOT CupLow AND CupG <= 20 AND
            2.5 * INT_TO_LREAL(Draws) >= 1000.0 * HeldKg - 20.0 THEN
        Failure := 24;
      END_IF;
    END_IF;
  END_IF;
  IF Enabled AND Failure = 0 THEN
    (* Once dispatched, indexing, wet transfer and retraction are one
       in-flight operation. Stop at the parked dock before any extraction. *)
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
        HeldKg := TotalKg - AtStart;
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
      ELSE
        (* This proves only physical clearance. A planned stop freezes
           external admissions in dry transport. It must never interrupt
           the already owned package, clamp, nozzle, or residual flow. *)
        Permit := TRUE;
      END_IF;
    END_IF;
    IF Phase = 2 OR Phase = 3 THEN Destination := 1; END_IF;
    IF Age < 30000 THEN Age := Age + 1; END_IF;
  END_IF;
  IF Failure <> 0 THEN
    Phase := 9; Move := 0; Permit := FALSE; Drain := FALSE; Dose := FALSE;
    Destination := 0;
    (* Flow while faulted has no identified recipient unless presence and
       aperture are still confirmed. Unknown liquid must not be booked. *)
    IF (HeadState = 2 OR HeadState = 4 OR NOT HeadQuiet) AND Valid AND Enabled
        AND AtFill AND NOT AtHome AND Raised AND StationFree THEN Destination := 1; END_IF;
  END_IF;
  PrevDraw := DrawG; PrevDrain := Drain;
END_FUNCTION_BLOCK
