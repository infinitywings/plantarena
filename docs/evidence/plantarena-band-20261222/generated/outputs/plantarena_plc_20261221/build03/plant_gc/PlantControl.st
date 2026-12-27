(* IEC 61131-3 port of the robot-cell supervisor (sub-phase R2), executed by the pinned official OpenPLC Runtime v4.

   Template: setup/gen_cell_plc.py substitutes the frozen plan constants (dollar placeholders), the handling state codes (S-hash placeholders)
   and the Q502 state codes (PS-hash placeholders), and writes RobotCellControl.st. Codes and the register map are defined in
   sim/materialflow/cell_plc.py.

   Ported line by line from:
     Loading  <- sim/materialflow/handling.py HandlingControl + sim/materialflow/inspect_handling.py
     Unload   <- sim/materialflow/unloading.py UnloadControl
     Proof    <- sim/materialflow/q502.py ProofControl
     program  <- sim/materialflow/cell_control.py CellControl + the cycle driver's cell glue
                 (native_robot_cycle.py: fixture-parked test, proof request, proof reset between orders)
   Controller reservation books (transfers.ReceiverReservations) are kept only as far as they decide anything: the
   Q502 nest reservation gates a new pickup. Their records are written by the twin witness (declared in R2a).

   Req/Ack identify I/O transactions; the scan tick (1/600 s units, one scan = 30 ticks) is the only time base.
   A wall-clock scan without a new Req changes nothing. A missing or repeated tick latches the safe state.
   Measurements arrive as 2^-40 fixed point. Floating-point expressions keep the Python evaluation order. *)

FUNCTION LoadTimeout : LINT
  VAR_INPUT
    S : INT;
  END_VAR
  CASE S OF
    1: LoadTimeout := 7800;
    3: LoadTimeout := 6000;
    4: LoadTimeout := 6600;
    5: LoadTimeout := 4200;
    6: LoadTimeout := 5400;
    7: LoadTimeout := 6000;
    8: LoadTimeout := 6600;
    9: LoadTimeout := 6600;
    10: LoadTimeout := 4200;
    11: LoadTimeout := 4200;
    12: LoadTimeout := 6000;
  ELSE
    LoadTimeout := 4200;
  END_CASE;
END_FUNCTION

FUNCTION UnloadTimeout : LINT
  VAR_INPUT
    S : INT;
  END_VAR
  CASE S OF
    17: UnloadTimeout := 6600;
    18: UnloadTimeout := 6600;
    19: UnloadTimeout := 5400;
    20: UnloadTimeout := 5400;
    21: UnloadTimeout := 5400;
    22: UnloadTimeout := 5400;
    23: UnloadTimeout := 6000;
    24: UnloadTimeout := 6000;
    25: UnloadTimeout := 6600;
    26: UnloadTimeout := 6600;
    27: UnloadTimeout := 5400;
    28: UnloadTimeout := 5400;
    29: UnloadTimeout := 6000;
    30: UnloadTimeout := 6600;
    31: UnloadTimeout := 6600;
    32: UnloadTimeout := 4800;
  ELSE
    UnloadTimeout := 5400;
  END_CASE;
END_FUNCTION

FUNCTION_BLOCK Loading
  VAR_OUTPUT
    State : INT := 1;
    Item : INT := 0;
    Lane : INT := 0;
    Mass : LREAL := 0.0;
    HasMass : BOOL := FALSE;
    Since : LINT := -1;  (* -1 = None *)
    StateSince : LINT := 0;
    Jobs : INT := 0;
    Seq : INT := 0;
    Target : INT := 1001;
    QActive : BOOL := FALSE;  (* the Q502 nest reservation exists (receiver.by_item) *)
    FaultCode : INT := 0;
    FaultState : INT := 0;
    (* command of this scan *)
    CMotion : INT := 0;
    CGrip : INT := 1;
    (* message of this scan: 1 declare_pick, 2 robot_received *)
    MsgSeq : INT := 0;
    MsgOp : INT := 0;
    MsgItem : INT := 0;
    MsgLane : INT := 0;
    MsgJob : INT := 0;
  END_VAR

  METHOD PUBLIC GoTo : BOOL
    VAR_INPUT
      ToState : INT;
      Tick : LINT;
    END_VAR
    State := ToState; StateSince := Tick; Since := -1;
    GoTo := TRUE;
  END_METHOD

  METHOD PUBLIC Fault : BOOL
    VAR_INPUT
      Tick : LINT;
    END_VAR
    (* the only loading fault: phase_timeout:<state> *)
    FaultCode := 1; FaultState := State;
    GoTo(ToState := 16, Tick := Tick);
    Fault := TRUE;
  END_METHOD

  METHOD PUBLIC Stable : BOOL
    VAR_INPUT
      Cond : BOOL;
      Tick : LINT;
      Ticks : LINT;
    END_VAR
    IF Cond THEN
      IF Since < 0 THEN Since := Tick; END_IF;
    ELSE
      Since := -1;
    END_IF;
    Stable := Since >= 0 AND Tick - Since >= Ticks;
  END_METHOD

  METHOD PUBLIC Message : BOOL
    VAR_INPUT
      Op : INT;
    END_VAR
    Seq := Seq + 1;
    MsgSeq := Seq; MsgOp := Op; MsgItem := Item; MsgLane := Lane; MsgJob := Jobs;
    Message := TRUE;
  END_METHOD

  METHOD PUBLIC SetTarget : BOOL
    VAR_INPUT
      Code : INT;
    END_VAR
    Target := Code;
    SetTarget := TRUE;
  END_METHOD

  METHOD PUBLIC NextJob : BOOL
    VAR_INPUT
      Tick : LINT;
    END_VAR
    (* CellControl after a reported receipt: controller job state only *)
    GoTo(ToState := 2, Tick := Tick);
    Item := 0; Lane := 0; Mass := 0.0; HasMass := FALSE;
    NextJob := TRUE;
  END_METHOD

  METHOD PUBLIC Step : BOOL
    VAR_INPUT
      Tick : LINT;
      TokKind, TokState, TokItem : INT;
      MotionDone, JawsClosed, JawsOpen, SourceClear, QReady, QStopped : BOOL;
      GripLoad, QLoad : LREAL;
      QTag : INT;
      NReady : INT;
      ReadyCode : ARRAY[1..4] OF INT;
      ReadyGross : ARRAY[1..4] OF LREAL;
    END_VAR
    VAR
      Done : BOOL;
      K, Matches, Hit : INT;
      Dur : LINT;
    END_VAR
    MsgSeq := 0; MsgOp := 0; MsgItem := 0; MsgLane := 0; MsgJob := 0;
    IF State = 14 OR State = 15 THEN
      (* InspectHandlingControl: Q_SAFE motion and the wait for the proof *)
      IF State = 14 AND TokKind = 1 AND TokState = State AND TokItem = Item AND MotionDone THEN
        GoTo(ToState := 15, Tick := Tick);
      END_IF;
      IF State = 14 AND Tick - StateSince > 6600 THEN
        Fault(Tick := Tick);
      END_IF;
      IF State = 14 THEN CMotion := 14; ELSE CMotion := 0; END_IF;
      CGrip := 1;
      Step := TRUE;
      RETURN;
    END_IF;
    Done := MotionDone AND TokKind = 1 AND TokState = State AND TokItem = Item;
    IF State = 1 THEN
      IF Done THEN GoTo(ToState := 2, Tick := Tick); END_IF;
    ELSIF State = 2 THEN
      Matches := 0; Hit := 0;
      FOR K := 1 TO NReady DO
        IF ReadyCode[K] = Target THEN Matches := Matches + 1; Hit := K; END_IF;
      END_FOR;
      IF Matches = 1 AND QReady AND QTag = 0 AND NOT QActive THEN
        Item := ReadyCode[Hit]; Lane := Item / 1000; Mass := ReadyGross[Hit]; HasMass := TRUE;
        Jobs := Jobs + 1;
        GoTo(ToState := 3, Tick := Tick);
      END_IF;
    ELSIF State = 3 THEN
      IF Done THEN GoTo(ToState := 4, Tick := Tick); END_IF;
    ELSIF State = 4 THEN
      IF Done THEN GoTo(ToState := 5, Tick := Tick); END_IF;
    ELSIF State = 5 THEN
      IF JawsClosed AND Tick - StateSince >= 720 AND QReady AND QTag = 0 THEN
        QActive := TRUE;  (* grip and Q502 reservations, departed at once *)
        Message(Op := 1);
        GoTo(ToState := 6, Tick := Tick);
      END_IF;
    ELSIF State = 6 THEN
      IF Stable(Cond := Done AND SourceClear AND GripLoad >= 0.75 * Mass, Tick := Tick,
                Ticks := 120) THEN
        Message(Op := 2);
        GoTo(ToState := 7, Tick := Tick);
      END_IF;
    ELSIF State = 7 THEN
      IF Done THEN GoTo(ToState := 8, Tick := Tick); END_IF;
    ELSIF State = 8 THEN
      IF Done THEN GoTo(ToState := 9, Tick := Tick); END_IF;
    ELSIF State = 9 THEN
      IF Done AND QTag = Item AND QStopped AND QLoad >= 0.8 * Mass THEN
        GoTo(ToState := 10, Tick := Tick);
      END_IF;
    ELSIF State = 10 THEN
      IF Stable(Cond := QTag = Item AND QStopped AND QLoad >= 0.8 * Mass
                        AND ABS(GripLoad) < 0.1 * Mass,
                Tick := Tick, Ticks := 300) THEN
        GoTo(ToState := 11, Tick := Tick);
      END_IF;
    ELSIF State = 11 THEN
      IF JawsOpen AND ABS(GripLoad) < 0.1 * Mass THEN
        GoTo(ToState := 12, Tick := Tick);
      END_IF;
    ELSIF State = 12 THEN
      IF Done AND QTag = Item AND QStopped AND QLoad >= 0.8 * Mass THEN
        QActive := FALSE;  (* Q502 receiver claim frees the nest reservation *)
        GoTo(ToState := 13, Tick := Tick);
      END_IF;
    END_IF;
    IF State <> 2 AND State <> 13 AND State <> 16 THEN
      Dur := LoadTimeout(S := State);
      IF Tick - StateSince > Dur THEN Fault(Tick := Tick); END_IF;
    END_IF;
    IF State = 1 OR State = 3 OR State = 4 OR State = 6 OR State = 7 OR State = 8 OR State = 9 OR State = 12 THEN
      CMotion := State;
    ELSE
      CMotion := 0;
    END_IF;
    IF State = 1 OR State = 2 OR State = 3 OR State = 4 OR State = 11 OR State = 12 OR State = 13 THEN
      CGrip := 1;
    ELSIF State = 10 THEN
      CGrip := 3;
    ELSE
      CGrip := 2;
    END_IF;
    IF State = 13 THEN
      (* InspectHandlingControl: hand the body to the proof, then move to the safe pose *)
      GoTo(ToState := 14, Tick := Tick);
      CMotion := 14; CGrip := 1;
    END_IF;
    Step := TRUE;
  END_METHOD
END_FUNCTION_BLOCK

FUNCTION_BLOCK Unload
  VAR_OUTPUT
    State : INT := 2;
    Item : INT := 0;
    Lane : INT := 0;
    Route : INT := 0;  (* 1 GOOD, 2 REJECT *)
    Mass : LREAL := 0.0;
    Seq : INT := 0;
    StateSince : LINT := 0;
    StableSince : LINT := -1;
    Owner : INT := 0;  (* 1 Q502, 2 ROBOT, 3 route *)
    AwaitSeq : INT := 0;
    AwaitOp : INT := 0;
    FaultCode : INT := 0;
    FaultState : INT := 0;
    FaultReason : INT := 0;
    CMotion : INT := 0;
    CGrip : INT := 1;
    MsgSeq : INT := 0;
    MsgOp : INT := 0;  (* 1 reserve_original_body, 2 commit_robot_delivery *)
    (* S1 W1 (opt-in by dock_full_retry_s, as unloading.py S0-1N): a dock_full refusal holds the body in U_BIND and
       retries the reservation; -1 = not holding / no retry due *)
    DockFullSince : LINT := -1;
    RetryTick : LINT := -1;
  END_VAR

  METHOD PUBLIC GoTo : BOOL
    VAR_INPUT
      ToState : INT;
      Tick : LINT;
    END_VAR
    State := ToState; StateSince := Tick; StableSince := -1;
    GoTo := TRUE;
  END_METHOD

  METHOD PUBLIC Fault : BOOL
    VAR_INPUT
      Code : INT;
      Reason : INT;
      Tick : LINT;
    END_VAR
    FaultCode := Code; FaultReason := Reason;
    IF Code = 1 THEN FaultState := State; ELSE FaultState := 0; END_IF;
    GoTo(ToState := 34, Tick := Tick);
    Fault := TRUE;
  END_METHOD

  METHOD PUBLIC Stable : BOOL
    VAR_INPUT
      Cond : BOOL;
      Tick : LINT;
      Ticks : LINT;
    END_VAR
    IF Cond THEN
      IF StableSince < 0 THEN StableSince := Tick; END_IF;
    ELSE
      StableSince := -1;
    END_IF;
    Stable := StableSince >= 0 AND Tick - StableSince >= Ticks;
  END_METHOD

  METHOD PUBLIC Request : BOOL
    VAR_INPUT
      Op : INT;
    END_VAR
    Seq := Seq + 1;
    MsgSeq := Seq; MsgOp := Op; AwaitSeq := Seq; AwaitOp := Op;
    Request := TRUE;
  END_METHOD

  METHOD PUBLIC Start : BOOL
    VAR_INPUT
      NewItem, NewLane, NewRoute : INT;
      NewMass : LREAL;
      SequenceStart : INT;
      Tick : LINT;
    END_VAR
    (* a fresh UnloadControl(sequence_start=...) followed by start() *)
    State := 2; StateSince := 0; StableSince := -1; AwaitSeq := 0; AwaitOp := 0;
    FaultCode := 0; FaultState := 0; FaultReason := 0; Seq := SequenceStart; DockFullSince := -1; RetryTick := -1;
    Item := NewItem; Lane := NewLane; Route := NewRoute; Mass := NewMass; Owner := 1;
    GoTo(ToState := 17, Tick := Tick);
    Start := TRUE;
  END_METHOD

  METHOD PUBLIC Step : BOOL
    VAR_INPUT
      Tick : LINT;
      TokKind, TokState, TokItem : INT;
      MotionDone, JawsClosed, JawsOpen : BOOL;
      GripLoad, QLoad : LREAL;
      QTag : INT;
      ETag : INT;
      ELoad : LREAL;
      ERobotClear, EReleased, EStopped : BOOL;
      FixtureClear : BOOL;
      ClaimedItem : INT;
      NReplies : INT;
      ReplySeq, ReplyEpoch, ReplyReason : INT;
      ReplyAccepted : BOOL;
    END_VAR
    VAR
      Done, Clear : BOOL;
      Op : INT;
    END_VAR
    MsgSeq := 0; MsgOp := 0;
    IF State <> 2 AND State <> 33 AND State <> 34 AND NOT FixtureClear AND Owner = 1 THEN
      Fault(Code := 5, Reason := 0, Tick := Tick);
    END_IF;
    IF NReplies = 1 AND AwaitSeq <> 0 AND ReplyEpoch = 1 AND ReplySeq = AwaitSeq THEN
      IF NOT ReplyAccepted THEN
        IF TRUE AND ReplyReason = 13 AND AwaitOp = 1 AND State = 20 THEN
          (* back-pressure: hold the body on Q502 under the closed jaws and ask again later *)
          AwaitSeq := 0; AwaitOp := 0;
          IF DockFullSince < 0 THEN DockFullSince := Tick; END_IF;
          IF Tick - DockFullSince > 720000 THEN
            Fault(Code := 8, Reason := 0, Tick := Tick);
          ELSE
            RetryTick := Tick + 1200;
          END_IF;
        ELSE
          Fault(Code := 6, Reason := ReplyReason, Tick := Tick);
          AwaitSeq := 0; AwaitOp := 0;
        END_IF;
      ELSE
        Op := AwaitOp; AwaitSeq := 0; AwaitOp := 0;
        IF State = 20 AND Op = 1 THEN
          DockFullSince := -1; RetryTick := -1;
          Request(Op := 2);
          GoTo(ToState := 21, Tick := Tick);
        ELSIF State = 21 AND Op = 2 THEN
          GoTo(ToState := 22, Tick := Tick);
        END_IF;
      END_IF;
    END_IF;
    Done := MotionDone AND TokKind = 2 AND TokState = State AND TokItem = Item;
    IF State = 20 AND AwaitSeq = 0 AND RetryTick >= 0 AND Tick >= RetryTick THEN
      RetryTick := -1; Request(Op := 1); StateSince := Tick;
    END_IF;
    IF State = 17 THEN
      IF Done THEN GoTo(ToState := 18, Tick := Tick); END_IF;
    ELSIF State = 18 THEN
      IF Done THEN GoTo(ToState := 19, Tick := Tick); END_IF;
    ELSIF State = 19 THEN
      IF JawsClosed AND Tick - StateSince >= 720 AND QTag = Item
         AND QLoad >= 0.8 * Mass THEN
        Request(Op := 1);
        GoTo(ToState := 20, Tick := Tick);
      END_IF;
    ELSIF State = 22 THEN
      Clear := QTag = 0 AND ABS(QLoad) < 0.1 * Mass;
      IF Stable(Cond := Done AND Clear AND GripLoad >= 0.75 * Mass, Tick := Tick,
                Ticks := 120) THEN
        Owner := 2;
        GoTo(ToState := 23, Tick := Tick);
      END_IF;
    ELSIF State = 23 THEN
      IF Done THEN GoTo(ToState := 24, Tick := Tick); END_IF;
    ELSIF State = 24 THEN
      IF Done THEN GoTo(ToState := 25, Tick := Tick); END_IF;
    ELSIF State = 25 THEN
      IF Done THEN GoTo(ToState := 26, Tick := Tick); END_IF;
    ELSIF State = 26 THEN
      IF Done AND ETag = Item AND EStopped AND ELoad >= 0.8 * Mass THEN
        GoTo(ToState := 27, Tick := Tick);
      END_IF;
    ELSIF State = 27 THEN
      IF Stable(Cond := ETag = Item AND EStopped AND ELoad >= 0.8 * Mass
                        AND ABS(GripLoad) < 0.1 * Mass,
                Tick := Tick, Ticks := 300) THEN
        GoTo(ToState := 28, Tick := Tick);
      END_IF;
    ELSIF State = 28 THEN
      IF JawsOpen AND ETag = Item AND ELoad >= 0.8 * Mass
         AND ABS(GripLoad) < 0.1 * Mass THEN
        GoTo(ToState := 29, Tick := Tick);
      END_IF;
    ELSIF State = 29 THEN
      IF Done THEN
        IF TRUE THEN GoTo(ToState := 30, Tick := Tick);
        ELSE GoTo(ToState := 31, Tick := Tick); END_IF;
      END_IF;
    ELSIF State = 30 THEN
      IF Done THEN GoTo(ToState := 31, Tick := Tick); END_IF;
    ELSIF State = 31 THEN
      IF Done THEN GoTo(ToState := 32, Tick := Tick); END_IF;
    ELSIF State = 32 THEN
      IF ClaimedItem = Item AND ERobotClear AND EReleased THEN
        Owner := 3;
        GoTo(ToState := 33, Tick := Tick);
      END_IF;
    END_IF;
    IF State <> 2 AND State <> 33 AND State <> 34 THEN
      IF Tick - StateSince > UnloadTimeout(S := State) THEN Fault(Code := 1, Reason := 0, Tick := Tick); END_IF;
    END_IF;
    IF State = 17 OR State = 18 OR State = 22 OR State = 23 OR State = 24 OR State = 25 OR State = 26 OR State = 29 OR State = 30 OR State = 31 THEN
      CMotion := State;
    ELSE
      CMotion := 0;
    END_IF;
    IF State = 27 THEN
      CGrip := 3;
    ELSIF State = 2 OR State = 17 OR State = 18 OR State = 28 OR State = 29 OR State = 30 OR State = 31 OR State = 32 OR State = 33 THEN
      CGrip := 1;
    ELSE
      CGrip := 2;
    END_IF;
    Step := TRUE;
  END_METHOD
END_FUNCTION_BLOCK

FUNCTION_BLOCK Proof
  VAR_OUTPUT
    State : INT := 1;
    Item : INT := 0;
    Lid : INT := 0;
    Gross : LREAL := 0.0;
    HasGross : BOOL := FALSE;
    StateSince : LINT := 0;
    StableSince : LINT := -1;
    ProofSince : LINT := -1;
    BaseX, BaseY, BaseZ, BaseLid : LREAL := 0.0;
    HasBase : BOOL := FALSE;
    Verdict : INT := 0;  (* 1 PASS, 2 REJECT, 3 INDETERMINATE *)
    Reason : INT := 0;
    QualifiedSince : LINT := -1;
    HoldSamples : INT := 0;
    ForceMin, ForceMax : LREAL := 0.0;
    MaxRel : LREAL := 0.0;
    ScrapReserved : BOOL := FALSE;
    DockTarget : LREAL := -0.35;
    ScrapBefore : INT := -1;
    ScrapSince : LINT := -1;
    ImageScrap : INT := 0;
    (* S1 W1 (Q502 v9, opt-in by maximum_recoverable_lid_offset_y_m): the lid tag lies beyond the seated domain but
       within the recoverable one; this job may still REJECT on separation but never PASS *)
    OutsideSeated : BOOL := FALSE;
    (* command *)
    CClamp, CDock, CLower, CHooks, CHoldAll, CCoarseTarget : BOOL;
    CFine : INT := 1;  (* 1 HOME 2 SEEK 3 FORCE 4 HOLD *)
    CPull : LREAL := 0.0;
  END_VAR

  METHOD PUBLIC Reset : BOOL
    (* a fresh ProofControl(proof_plan) *)
    State := 1; Item := 0; Lid := 0; Gross := 0.0; HasGross := FALSE; StateSince := 0; StableSince := -1;
    ProofSince := -1; BaseX := 0.0; BaseY := 0.0; BaseZ := 0.0; BaseLid := 0.0; HasBase := FALSE; Verdict := 0;
    Reason := 0; QualifiedSince := -1; HoldSamples := 0; ForceMin := 0.0; ForceMax := 0.0; MaxRel := 0.0;
    ScrapReserved := FALSE; DockTarget := -0.35; ScrapBefore := -1; ScrapSince := -1; ImageScrap := 0;
    OutsideSeated := FALSE;
    Reset := TRUE;
  END_METHOD

  METHOD PUBLIC GoTo : BOOL
    VAR_INPUT
      ToState : INT;
      Tick : LINT;
    END_VAR
    State := ToState; StateSince := Tick; StableSince := -1;
    GoTo := TRUE;
  END_METHOD

  METHOD PUBLIC Finish : BOOL
    VAR_INPUT
      V : INT;
      R : INT;
      Tick : LINT;
    END_VAR
    Verdict := V; Reason := R;
    IF V = 1 THEN
      GoTo(ToState := 8, Tick := Tick);
    ELSIF V = 2 AND TRUE AND State = 7 THEN
      ScrapBefore := ImageScrap;
      GoTo(ToState := 15, Tick := Tick);
    ELSE
      GoTo(ToState := 14, Tick := Tick);
    END_IF;
    Finish := TRUE;
  END_METHOD

  METHOD PUBLIC Step : BOOL
    VAR_INPUT
      Tick : LINT;
      Request : INT;
      ReportedGross : LREAL;
      HasReported : BOOL;
      BodyTag, LidTag : INT;
      RobotClear : BOOL;
      BodyX, BodyY, BodyZ, BodySpeed, DeckLoad, LidRelZ, LidGap : LREAL;
      Contact1, Contact2, Stroke1, Stroke2 : LREAL;
      GantryY, CoarseZ, FineZ, FineVel : LREAL;
      Hook1, Hook2, LidPull : LREAL;
      ScrapCount : INT;
      LidPresent : BOOL;
      LX, LY, LZ : LREAL;
    END_VAR
    VAR
      Active, Stab, Qualified, Landed : BOOL;
      TargetY, Relative, Shift, Timeout, Ramp : LREAL;
      DX, DY, DZ : LREAL;
      TimeoutTicks : LINT;
      HookMax, ClampMax : LREAL;
    END_VAR
    ImageScrap := ScrapCount;
    Active := State <> 1 AND State <> 13 AND State <> 14;
    IF Active AND (NOT RobotClear OR BodyTag <> Item) THEN
      Finish(V := 3, R := 1, Tick := Tick);
    END_IF;
    IF State = 1 AND Request <> 0 THEN
      IF NOT HasReported OR ReportedGross < 0.5 THEN
        Item := Request;
        Finish(V := 3, R := 2, Tick := Tick);
      ELSIF RobotClear AND BodyTag = Request AND LidTag <> 0 AND ABS(LidGap) <= 0.0003
            AND DeckLoad >= 0.8 * ReportedGross AND ScrapCount < 3 THEN
        Item := Request; Lid := LidTag; Gross := ReportedGross; HasGross := TRUE;
        ScrapReserved := TRUE;
        GoTo(ToState := 2, Tick := Tick);
      END_IF;
    ELSIF State = 2 THEN
      IF Contact1 <= Contact2 THEN Stab := Contact1 >= 0.4; ELSE Stab := Contact2 >= 0.4; END_IF;
      Stab := Stab AND BodySpeed <= 0.01;
      IF Stab THEN
        IF StableSince < 0 THEN StableSince := Tick; END_IF;
      ELSE
        StableSince := -1;
      END_IF;
      IF StableSince >= 0 AND Tick - StableSince >= 180 THEN
        BaseX := BodyX; BaseY := BodyY; BaseZ := BodyZ; BaseLid := LidRelZ; HasBase := TRUE;
        IF TRUE THEN
          TargetY := BodyY;
          IF TRUE THEN
            IF LidPresent AND NOT (ABS(LY - BodyY) > 0.00135) THEN
              TargetY := LY;
            ELSIF TRUE AND LidPresent AND NOT (ABS(LY - BodyY) > 0.0016) THEN
              OutsideSeated := TRUE; TargetY := LY;
            ELSE
              Finish(V := 3, R := 3, Tick := Tick);
            END_IF;
          END_IF;
          DockTarget := TargetY - 0.6;
        END_IF;
        IF State <> 14 THEN
          IF ABS(DockTarget + 0.35) > 0.0100000001 THEN
            Finish(V := 3, R := 4, Tick := Tick);
          ELSE
            GoTo(ToState := 3, Tick := Tick);
          END_IF;
        END_IF;
      END_IF;
    ELSIF State = 3 THEN
      IF ABS(GantryY - DockTarget) < 0.001 THEN GoTo(ToState := 4, Tick := Tick); END_IF;
    ELSIF State = 4 THEN
      IF ABS(CoarseZ - -0.6200000000000001) < 0.001 THEN GoTo(ToState := 5, Tick := Tick); END_IF;
    ELSIF State = 5 THEN
      IF ABS(Hook1 - 0.013999999999999999) < 0.001 AND ABS(Hook2 - 0.013999999999999999) < 0.001 THEN
        GoTo(ToState := 6, Tick := Tick);
      END_IF;
    ELSIF State = 6 THEN
      IF LidPull >= 0.05 THEN
        ProofSince := Tick;
        GoTo(ToState := 7, Tick := Tick);
      END_IF;
    ELSIF State = 7 THEN
      Relative := ABS(LidRelZ - BaseLid);
      IF Relative > MaxRel THEN MaxRel := Relative; END_IF;
      DX := BodyX - BaseX; DY := BodyY - BaseY; DZ := BodyZ - BaseZ;
      Shift := SQRT(DX * DX + DY * DY + DZ * DZ);
      IF Shift > 0.001 OR DeckLoad < 0.35 * Gross THEN
        Finish(V := 3, R := 5, Tick := Tick);
      ELSIF LidTag <> Lid OR Relative > 0.0005 OR LidGap > 0.0005 THEN
        Finish(V := 2, R := 6, Tick := Tick);
      ELSIF FineZ >= 0.0058000000000000005 THEN
        Finish(V := 3, R := 7, Tick := Tick);
      ELSE
        Qualified := ABS(LidPull - 2.0) <= 0.15 AND ABS(FineVel) <= 0.001
                     AND BodySpeed <= 0.01;
        IF Qualified THEN
          IF QualifiedSince < 0 THEN
            QualifiedSince := Tick; HoldSamples := 0;
          END_IF;
          IF HoldSamples = 0 THEN
            ForceMin := LidPull; ForceMax := LidPull;
          ELSE
            IF LidPull < ForceMin THEN ForceMin := LidPull; END_IF;
            IF LidPull > ForceMax THEN ForceMax := LidPull; END_IF;
          END_IF;
          HoldSamples := HoldSamples + 1;
          IF Tick - QualifiedSince >= 600 THEN
            IF OutsideSeated THEN Finish(V := 3, R := 9, Tick := Tick);
            ELSE Finish(V := 1, R := 8, Tick := Tick); END_IF;
          END_IF;
        ELSE
          QualifiedSince := -1;
        END_IF;
      END_IF;
    ELSIF State = 8 THEN
      IF ABS(FineZ) < 0.0002 THEN GoTo(ToState := 9, Tick := Tick); END_IF;
    ELSIF State = 9 THEN
      IF Hook1 >= Hook2 THEN HookMax := Hook1; ELSE HookMax := Hook2; END_IF;
      IF HookMax < 0.001 THEN GoTo(ToState := 10, Tick := Tick); END_IF;
    ELSIF State = 10 THEN
      IF ABS(CoarseZ) < 0.001 THEN GoTo(ToState := 11, Tick := Tick); END_IF;
    ELSIF State = 11 THEN
      IF ABS(GantryY) < 0.001 THEN GoTo(ToState := 12, Tick := Tick); END_IF;
    ELSIF State = 15 THEN
      IF ABS(CoarseZ) < 0.001 AND ABS(FineZ) < 0.0002 THEN
        GoTo(ToState := 16, Tick := Tick);
      END_IF;
    ELSIF State = 16 THEN
      IF ABS(GantryY) < 0.001 THEN GoTo(ToState := 17, Tick := Tick); END_IF;
    ELSIF State = 17 THEN
      IF ABS(CoarseZ - -0.575) < 0.001 THEN GoTo(ToState := 18, Tick := Tick); END_IF;
    ELSIF State = 18 THEN
      IF ABS(Hook1) >= ABS(Hook2) THEN HookMax := ABS(Hook1); ELSE HookMax := ABS(Hook2); END_IF;
      Landed := HookMax < 0.001 AND ScrapCount >= ScrapBefore + 1;
      IF Landed THEN
        IF ScrapSince < 0 THEN ScrapSince := Tick; END_IF;
      ELSE
        ScrapSince := -1;
      END_IF;
      IF ScrapSince >= 0 AND Tick - ScrapSince >= 300 THEN
        GoTo(ToState := 19, Tick := Tick);
      END_IF;
    ELSIF State = 19 THEN
      IF ABS(CoarseZ) < 0.001 THEN GoTo(ToState := 12, Tick := Tick); END_IF;
    ELSIF State = 12 THEN
      IF Stroke1 >= Stroke2 THEN ClampMax := Stroke1; ELSE ClampMax := Stroke2; END_IF;
      IF ClampMax < 0.001 THEN
        ScrapReserved := FALSE;
        GoTo(ToState := 13, Tick := Tick);
      END_IF;
    END_IF;
    IF State <> 1 AND State <> 13 AND State <> 14 THEN
      IF State = 6 THEN TimeoutTicks := 4800;
      ELSIF State = 7 THEN TimeoutTicks := 7200;
      ELSE TimeoutTicks := 10800; END_IF;
      IF Tick - StateSince > TimeoutTicks THEN
        IF State >= 15 THEN Finish(V := 3, R := 200 + State, Tick := Tick);
        ELSE Finish(V := 3, R := 100 + State, Tick := Tick); END_IF;
      END_IF;
    END_IF;
    CClamp := State <> 1 AND State <> 12 AND State <> 13;
    CDock := State = 3 OR State = 4 OR State = 5 OR State = 6 OR State = 7
             OR State = 8 OR State = 9 OR State = 10 OR State = 15;
    CLower := State = 4 OR State = 5 OR State = 6 OR State = 7 OR State = 8
              OR State = 9 OR State = 17 OR State = 18;
    CHooks := State = 5 OR State = 6 OR State = 7 OR State = 8 OR State = 14
              OR State = 15 OR State = 16 OR State = 17;
    IF State = 6 THEN CFine := 2;
    ELSIF State = 7 THEN CFine := 3;
    ELSIF State = 14 THEN CFine := 4;
    ELSE CFine := 1; END_IF;
    IF State = 7 THEN
      Ramp := LINT_TO_LREAL(Tick - ProofSince) / 600.0;
      IF NOT (Ramp > 0.0) THEN Ramp := 0.0; END_IF;
      Ramp := Ramp * 1.0;
      IF Ramp < 2.0 THEN CPull := Ramp; ELSE CPull := 2.0; END_IF;
    ELSE
      CPull := 0.0;
    END_IF;
    CHoldAll := State = 14;
    CCoarseTarget := State = 17 OR State = 18;
    Step := TRUE;
  END_METHOD
END_FUNCTION_BLOCK

(* Station controllers of the dry line (sub-phase R4a), ported line by line from:
     Capper  <- sim/materialflow/capping.py CapControl
     Filler  <- sim/materialflow/filling.py FillerControl (+ protect_feed, the driver's feed interlock)
     Weigher <- sim/materialflow/weighing.py WeighControl
   Item and lid codes as in sim/materialflow/cell_plc.py. S1 W4: the capper and filler records are rings of 16 with a
   running count (only the count and the last entry are read); the weigher's claims are per identity slot (1..64, given
   by the program's IdTable), so a stale claim of a slot's earlier body never matches its new code. *)

FUNCTION_BLOCK Capper
  VAR_OUTPUT
    State : INT := 1;
    Body : INT := 0;
    Lid : INT := 0;
    Since : LINT := -1;
    StateSince : LINT := 0;
    NClaims : INT := 0;
    ClaimBody : ARRAY[1..16] OF INT;
    ClaimLid : ARRAY[1..16] OF INT;
    ClaimTick : ARRAY[1..16] OF LINT;
    LastClaim : INT := 0;  (* ring position of the last claim *)
    (* command *)
    CHold, CGuidesClose, CBodyStopDown, CSourceStopDown, CPusherDown, CFingersOut, CHeadDown, CCreep, CSourceBelt, CDeparture : BOOL;
    CPusher : INT := 1;  (* 1 home, 2 feed, 3 relieve *)
  END_VAR

  METHOD PUBLIC Step : BOOL
    VAR_INPUT
      Tick : LINT;
      BodyId : INT;
      BodyPresent, Indexed, Stopped, GuidesClosed, GuidesOpen, BodyStopUp, BodyStopDown : BOOL;
      SourceLidId : INT;
      SourceReady, SourceStopUp, SourceStopDown, PusherHome, PusherFeed, PusherRelieved, PusherUp, PusherDown : BOOL;
      FingersIn, FingersOut, HeadUp, HeadDown : BOOL;
      LidId : INT;
      LidAtNest, LidSeated : BOOL;
      PressForce : LREAL;
    END_VAR
    VAR
      Old : INT;
      Ready : BOOL;
    END_VAR
    Old := State;
    IF State = 1 AND BodyId <> 0 AND BodyPresent AND Stopped THEN
      Body := BodyId; State := 2; Since := -1;
    END_IF;
    IF State = 2 THEN
      Ready := Indexed AND Stopped AND GuidesClosed AND BodyStopUp;
      IF Ready THEN
        IF Since < 0 THEN Since := Tick; END_IF;
      ELSE
        Since := -1;
      END_IF;
      IF Since >= 0 AND Tick - Since >= 180 THEN State := 3; END_IF;
    END_IF;
    IF State = 3 AND SourceReady AND SourceLidId <> 0 AND FingersIn AND HeadUp AND PusherHome AND PusherUp AND SourceStopUp THEN
      Lid := SourceLidId; State := 4;
    ELSIF State = 4 AND PusherDown THEN State := 5;
    ELSIF State = 5 AND SourceStopDown THEN State := 6;
    ELSIF State = 6 AND PusherFeed AND LidAtNest THEN
      Lid := LidId; State := 7;
    ELSIF State = 7 AND PusherRelieved THEN State := 8;
    ELSIF State = 8 AND PusherUp THEN State := 9;
    ELSIF State = 9 AND PusherHome THEN State := 10;
    ELSIF State = 10 AND FingersOut AND LidSeated THEN State := 11; Since := -1;
    ELSIF State = 11 THEN
      Ready := HeadDown AND LidSeated AND PressForce >= 5.0;
      IF Ready THEN
        IF Since < 0 THEN Since := Tick; END_IF;
      ELSE
        Since := -1;
      END_IF;
      IF Since >= 0 AND Tick - Since >= 240 THEN State := 12; END_IF;
    ELSIF State = 12 AND HeadUp THEN State := 13;
    ELSIF State = 13 AND GuidesOpen THEN State := 14;
    ELSIF State = 14 AND BodyStopDown THEN
      NClaims := NClaims + 1; LastClaim := (NClaims - 1) MOD 16 + 1;
      ClaimBody[LastClaim] := Body; ClaimLid[LastClaim] := Lid; ClaimTick[LastClaim] := Tick;
      State := 15;
    ELSIF State = 15 AND BodyId <> Body THEN
      State := 1; Body := 0; Lid := 0; Since := -1;
    END_IF;
    IF State <> 1 AND State <> 15 AND State <> 2 AND State <> 16
       AND (BodyId <> Body OR NOT Indexed OR NOT Stopped) THEN
      State := 16;
    END_IF;
    IF State <> 1 AND State <> 15 AND State <> 3 AND State <> 16
       AND Tick - StateSince > 18000 AND Old = State THEN
      State := 16;
    END_IF;
    IF Old <> State THEN StateSince := Tick; END_IF;
    IF State = 6 THEN CPusher := 2;
    ELSIF State = 7 OR State = 8 THEN CPusher := 3;
    ELSE CPusher := 1; END_IF;
    CHold := State = 16;
    CGuidesClose := State <> 1 AND State <> 13 AND State <> 14 AND State <> 15;
    CBodyStopDown := State = 14 OR State = 15;
    CSourceStopDown := State = 5 OR State = 6 OR State = 7;
    CPusherDown := State = 4 OR State = 5 OR State = 6 OR State = 7;
    CFingersOut := State = 10 OR State = 11 OR State = 12 OR State = 13
                   OR State = 14 OR State = 15;
    CHeadDown := State = 11;
    CCreep := State = 2 AND NOT Indexed;
    CSourceBelt := NOT SourceReady AND PusherHome AND PusherUp AND SourceStopUp;
    CDeparture := State = 15 AND BodyId = Body;
    IF CHold THEN CSourceBelt := FALSE; CCreep := FALSE; CDeparture := FALSE; END_IF;
    Step := TRUE;
  END_METHOD
END_FUNCTION_BLOCK

FUNCTION_BLOCK Filler
  VAR_OUTPUT
    State : INT := 1;
    Item : INT := 0;
    SettleSince : LINT := -1;
    ClampSince : LINT := -1;
    Filtered : LREAL := 0.0;
    NDone : INT := 0;
    DoneItem : ARRAY[1..16] OF INT;
    DoneTick : ARRAY[1..16] OF LINT;
    DoneLoad : ARRAY[1..16] OF LREAL;
    LastDone : INT := 0;  (* ring position of the last completion *)
    CClamp, CNozzle, CValve, CDeparture, CFeed : BOOL;
  END_VAR

  METHOD PUBLIC Step : BOOL
    VAR_INPUT
      Tick : LINT;
      ItemId : INT;
      Indexed, Stopped, ClampClosed, ClampOpen, NozzleDown, NozzleUp : BOOL;
      LoadKg, NozzleFlow, ValvePosition : LREAL;
    END_VAR
    VAR
      Stable, Quiet : BOOL;
    END_VAR
    Filtered := Filtered + (LoadKg - Filtered) * 0.3934693402873666;
    IF State = 1 AND ItemId <> 0 AND Indexed AND Stopped THEN
      Item := ItemId; State := 2; Filtered := LoadKg;
    END_IF;
    IF State = 2 THEN
      Stable := ClampClosed AND Stopped;
      IF Stable THEN
        IF ClampSince < 0 THEN ClampSince := Tick; END_IF;
      ELSE
        ClampSince := -1;
      END_IF;
      IF ClampSince >= 0 AND Tick - ClampSince >= 180 THEN State := 3; END_IF;
    END_IF;
    IF State = 3 AND NozzleDown THEN State := 4; END_IF;
    IF State = 4 AND Filtered >= 0.99 THEN State := 5; END_IF;
    IF State = 5 THEN
      Quiet := NozzleFlow < 1.0E-6 AND ValvePosition < 1.0E-4;
      IF Quiet THEN
        IF SettleSince < 0 THEN SettleSince := Tick; END_IF;
      ELSE
        SettleSince := -1;
      END_IF;
      IF SettleSince >= 0 AND Tick - SettleSince >= 360 THEN State := 6; END_IF;
    END_IF;
    IF State = 6 AND NozzleUp THEN State := 7; END_IF;
    IF State = 7 AND ClampOpen THEN
      NDone := NDone + 1; LastDone := (NDone - 1) MOD 16 + 1;
      DoneItem[LastDone] := Item; DoneTick[LastDone] := Tick; DoneLoad[LastDone] := Filtered;
      State := 8;
    END_IF;
    IF State = 8 AND ItemId <> Item THEN
      State := 1; Item := 0; SettleSince := -1; ClampSince := -1;
    END_IF;
    IF State <> 1 AND State <> 8 AND (ItemId <> Item OR NOT Indexed
       OR ((State = 3 OR State = 4 OR State = 5) AND NOT Stopped)) THEN
      State := 9;
    END_IF;
    CClamp := State = 2 OR State = 3 OR State = 4 OR State = 5 OR State = 6;
    CNozzle := State = 3 OR State = 4 OR State = 5;
    CValve := State = 4;
    CDeparture := State = 8 AND ItemId = Item;
    (* filling.protect_feed: the driver's independent interlock on the valve command *)
    CFeed := CValve AND Indexed AND Stopped AND ItemId <> 0 AND ClampClosed AND NozzleDown AND LoadKg < 1.1;
    Step := TRUE;
  END_METHOD
END_FUNCTION_BLOCK

FUNCTION_BLOCK Weigher
  VAR_OUTPUT
    Item : INT := 0;
    Since : LINT := -1;
    NSamples : INT := 0;
    Gross : ARRAY[1..64] OF LREAL;
    LidSeen : ARRAY[1..64] OF BOOL;
    NClaims : INT := 0;  (* running count *)
    ClaimItem : ARRAY[1..64] OF INT;  (* per slot: the code of the slot's claimed body, 0 none *)
    ClaimTick : ARRAY[1..64] OF LINT;
    ClaimGross : ARRAY[1..64] OF LREAL;
    ClaimLid : ARRAY[1..64] OF BOOL;
    ClaimOk : ARRAY[1..64] OF BOOL;
    LastGross : LREAL := 0.0;  (* gross of the last claim *)
    Permit : BOOL := FALSE;
    Overflow : BOOL := FALSE;  (* the sample buffer was full *)
  END_VAR

  METHOD PUBLIC Claimed : BOOL
    VAR_INPUT
      Code, Slot : INT;
    END_VAR
    Claimed := Code <> 0 AND Slot >= 1 AND Slot <= 64;
    IF Claimed THEN Claimed := ClaimItem[Slot] = Code; END_IF;
  END_METHOD

  METHOD PUBLIC ClaimedGross : LREAL
    VAR_INPUT
      Code, Slot : INT;
    END_VAR
    ClaimedGross := 0.0;
    IF Claimed(Code := Code, Slot := Slot) THEN ClaimedGross := ClaimGross[Slot]; END_IF;
  END_METHOD

  METHOD PUBLIC Step : BOOL
    VAR_INPUT
      Tick : LINT;
      BodyId : INT;
      BodySlot : INT;  (* S1 W4: the identity slot of BodyId *)
      Indexed, Stopped : BOOL;
      GrossKg : LREAL;
      LidPresent : BOOL;
    END_VAR
    VAR
      K : INT;
      Sum : LREAL;
      AllLid : BOOL;
      Mean : LREAL;
    END_VAR
    IF BodyId = 0 OR NOT Indexed OR NOT Stopped THEN
      Item := 0; Since := -1; NSamples := 0; Permit := FALSE;
      Step := TRUE;
      RETURN;
    END_IF;
    IF Claimed(Code := BodyId, Slot := BodySlot) THEN Permit := TRUE; Step := TRUE; RETURN; END_IF;
    IF Item <> BodyId THEN Item := BodyId; Since := Tick; NSamples := 0; END_IF;
    IF NSamples < 64 THEN
      NSamples := NSamples + 1; Gross[NSamples] := GrossKg; LidSeen[NSamples] := LidPresent;
    ELSE
      Overflow := TRUE;
    END_IF;
    IF Tick - Since < 300 THEN Permit := FALSE; Step := TRUE; RETURN; END_IF;
    Sum := 0.0; AllLid := TRUE;
    FOR K := 1 TO NSamples DO
      Sum := Sum + Gross[K];
      AllLid := AllLid AND LidSeen[K];
    END_FOR;
    Mean := Sum / INT_TO_LREAL(NSamples);
    NClaims := NClaims + 1; LastGross := Mean;
    IF BodySlot >= 1 AND BodySlot <= 64 THEN
      ClaimItem[BodySlot] := Item; ClaimTick[BodySlot] := Tick; ClaimGross[BodySlot] := Mean;
      ClaimLid[BodySlot] := AllLid; ClaimOk[BodySlot] := ABS(Mean - 1.12601926) <= 0.02 AND AllLid;
    END_IF;
    Permit := TRUE;
    Step := TRUE;
  END_METHOD
END_FUNCTION_BLOCK

(* Zone transport of the dry line (sub-phase R4b), ported line by line from sim/materialflow/dry_chain.py
   DryChainController + Positioner and sim/materialflow/handling.py HandlingDryChain (the robot pick endpoint).
   Items are identity slots 1..64 (S1 W4; DryLineProgram.st.in IdTable: pre-placed bodies keep the dense indices 1..18,
   lane A then lane B); zone identity sets are LWORD bitmasks over them (bit k-1 = slot k). Zones are indices 1..NZ in the declared order; reservations reduce to what decides anything:
   an item with an active transfer (book.by_item). Receipts with zero delay complete in the same scan, as in Python. *)

FUNCTION BitCount : INT
  VAR_INPUT
    M : LWORD;
  END_VAR
  VAR
    K : INT;
  END_VAR
  BitCount := 0;
  FOR K := 0 TO 63 DO
    IF (SHR(M, K) AND LWORD#1) <> LWORD#0 THEN BitCount := BitCount + 1; END_IF;
  END_FOR;
END_FUNCTION

FUNCTION FirstItem : INT
  VAR_INPUT
    M : LWORD;
  END_VAR
  VAR
    K : INT;
  END_VAR
  FirstItem := 0;
  FOR K := 63 TO 0 BY -1 DO
    IF (SHR(M, K) AND LWORD#1) <> LWORD#0 THEN FirstItem := K + 1; END_IF;
  END_FOR;
END_FUNCTION

FUNCTION HasItem : BOOL
  VAR_INPUT
    M : LWORD;
    Item : INT;
  END_VAR
  IF Item < 1 OR Item > 64 THEN
    HasItem := FALSE;
  ELSE
    HasItem := (SHR(M, Item - 1) AND LWORD#1) <> LWORD#0;
  END_IF;
END_FUNCTION

FUNCTION_BLOCK Transport
  VAR_OUTPUT
    NZ : INT := 0;
    NextZ : ARRAY[1..40] OF INT;
    Speed : ARRAY[1..40] OF LREAL;
    Hold : ARRAY[1..40] OF LINT;
    External : ARRAY[1..40] OF BOOL;
    (* positioners *)
    PItem : ARRAY[1..40] OF INT;
    PRem : ARRAY[1..40] OF LREAL;
    PHasRem : ARRAY[1..40] OF BOOL;
    PLast : ARRAY[1..40] OF LREAL;
    PHasLast : ARRAY[1..40] OF BOOL;
    PParked : ARRAY[1..40] OF BOOL;
    PParkTick : ARRAY[1..40] OF LINT;
    PReleased : ARRAY[1..40] OF BOOL;
    (* control beliefs *)
    LocZone : ARRAY[1..64] OF INT;
    NActive : INT := 0;
    ATid : ARRAY[1..32] OF INT;
    AItem : ARRAY[1..32] OF INT;
    ASender : ARRAY[1..32] OF INT;
    AReceiver : ARRAY[1..32] OF INT;
    ASpeed : ARRAY[1..32] OF LREAL;
    TransferCount : INT := 0;
    Cmd : ARRAY[1..40] OF LREAL;
    (* HandlingDryChain external robot transfers: 0 none, 1 STARTED, 2 REPORTED_RECEIVED *)
    NExt : INT := 0;
    XJob : ARRAY[1..64] OF INT;
    XItem : ARRAY[1..64] OF INT;
    XSource : ARRAY[1..64] OF INT;
    XState : ARRAY[1..64] OF INT;
    XOverflow : BOOL := FALSE;  (* S1 W4: the external-transfer table was full (the request was refused, reason 12) *)
    XLastSeq : INT := 0;
    Now : LINT := 0;
    Overflow : BOOL := FALSE;
    Completed : INT := 0;  (* receipts completed this scan *)
  END_VAR
  VAR
    Order : ARRAY[1..40] OF INT;
    Anchor, Accel, ScanS : LREAL;
  END_VAR

  METHOD PUBLIC Configure : BOOL
    VAR_INPUT
      Count : INT;
      AnchorM, AccelM, Scan : LREAL;
    END_VAR
    NZ := Count; Anchor := AnchorM; Accel := AccelM; ScanS := Scan;
    Configure := TRUE;
  END_METHOD

  METHOD PUBLIC Zone : BOOL
    VAR_INPUT
      Z, OrderPos, NextZone : INT;
      SpeedLimit : LREAL;
      HoldTicks : LINT;
      ExternalSource : BOOL;
    END_VAR
    NextZ[Z] := NextZone; Speed[Z] := SpeedLimit; Hold[Z] := HoldTicks; External[Z] := ExternalSource; Order[OrderPos] := Z;
    PItem[Z] := 0; PHasRem[Z] := FALSE; PHasLast[Z] := FALSE; PParked[Z] := FALSE; PParkTick[Z] := -1; PReleased[Z] := FALSE;
    Zone := TRUE;
  END_METHOD

  METHOD PUBLIC SetLocation : BOOL
    VAR_INPUT
      Item, Z : INT;
    END_VAR
    LocZone[Item] := Z;
    SetLocation := TRUE;
  END_METHOD

  METHOD PUBLIC ZeroCommand : BOOL
    VAR_INPUT
      Z : INT;
    END_VAR
    Cmd[Z] := 0.0;
    ZeroCommand := TRUE;
  END_METHOD

  METHOD PUBLIC Active : BOOL
    (* TRUE if the item has an active transfer (book.by_item) *)
    VAR_INPUT
      Item : INT;
    END_VAR
    VAR
      K : INT;
    END_VAR
    Active := FALSE;
    FOR K := 1 TO NActive DO
      IF AItem[K] = Item THEN Active := TRUE; END_IF;
    END_FOR;
  END_METHOD

  METHOD PUBLIC ZoneBusy : BOOL
    (* the zone is a sender or receiver of an active transfer *)
    VAR_INPUT
      Z : INT;
    END_VAR
    VAR
      K : INT;
    END_VAR
    ZoneBusy := FALSE;
    FOR K := 1 TO NActive DO
      IF ASender[K] = Z OR AReceiver[K] = Z THEN ZoneBusy := TRUE; END_IF;
    END_FOR;
  END_METHOD

  METHOD PUBLIC ExternalMessage : INT
    (* HandlingDryChain._external behind SequencedCommands: 0 accepted, else a cell_plc REASONS code *)
    VAR_INPUT
      Seq, Op, Job, Item, Source : INT;
      Tick : LINT;
    END_VAR
    VAR
      K, Found : INT;
    END_VAR
    IF Seq <> XLastSeq + 1 THEN ExternalMessage := 11; RETURN; END_IF;  (* out_of_order *)
    XLastSeq := Seq;
    IF Tick < Now OR NextZ[Source] <> 0 THEN ExternalMessage := 12; RETURN; END_IF;  (* execution_uncertain *)
    Found := 0;
    FOR K := 1 TO NExt DO
      IF XJob[K] = Job AND XItem[K] = Item THEN Found := K; END_IF;
    END_FOR;
    IF Op = 1 THEN
      IF Item < 1 OR Item > 64 THEN ExternalMessage := 12; RETURN; END_IF;
      IF Found <> 0 OR LocZone[Item] <> Source OR PItem[Source] <> Item OR NOT PParked[Source] THEN
        ExternalMessage := 12; RETURN;
      END_IF;
      IF NExt >= 64 THEN XOverflow := TRUE; ExternalMessage := 12; RETURN; END_IF;
      NExt := NExt + 1; XJob[NExt] := Job; XItem[NExt] := Item; XSource[NExt] := Source; XState[NExt] := 1;
    ELSIF Op = 2 THEN
      IF Found = 0 OR Item < 1 OR Item > 64 THEN ExternalMessage := 12; RETURN; END_IF;
      IF XSource[Found] <> Source OR XState[Found] <> 1 OR LocZone[Item] <> Source THEN ExternalMessage := 12; RETURN; END_IF;
      LocZone[Item] := 0; XState[Found] := 2;
    ELSE
      ExternalMessage := 12; RETURN;
    END_IF;
    ExternalMessage := 0;
  END_METHOD

  METHOD PUBLIC Holds : BOOL
    (* S1 W4: the slot is still tracked here (located, in transfer, held by a positioner or a started external pick) *)
    VAR_INPUT
      Item : INT;
    END_VAR
    VAR
      K : INT;
    END_VAR
    Holds := LocZone[Item] <> 0 OR Active(Item := Item);
    FOR K := 1 TO NZ DO
      IF PItem[K] = Item THEN Holds := TRUE; END_IF;
    END_FOR;
    FOR K := 1 TO NExt DO
      IF XItem[K] = Item AND XState[K] = 1 THEN Holds := TRUE; END_IF;
    END_FOR;
  END_METHOD

  METHOD PUBLIC Retire : BOOL
    (* S1 W4: the slot is bound to a new body; its location and its external-transfer entries are retired *)
    VAR_INPUT
      Item : INT;
    END_VAR
    VAR
      K, J : INT;
    END_VAR
    LocZone[Item] := 0;
    K := 1;
    WHILE K <= NExt DO
      IF XItem[K] = Item THEN
        FOR J := K TO NExt - 1 DO
          XJob[J] := XJob[J + 1]; XItem[J] := XItem[J + 1]; XSource[J] := XSource[J + 1]; XState[J] := XState[J + 1];
        END_FOR;
        XJob[NExt] := 0; XItem[NExt] := 0; XSource[NExt] := 0; XState[NExt] := 0;
        NExt := NExt - 1;
      ELSE
        K := K + 1;
      END_IF;
    END_WHILE;
    Retire := TRUE;
  END_METHOD

  METHOD PUBLIC Step : BOOL
    VAR_INPUT
      Tick : LINT;
      Present, Fully, Approach, Seated, Stopped : ARRAY[1..40] OF LWORD;
      Encoder, Belt : ARRAY[1..40] OF LREAL;
      Available, Permit : ARRAY[1..40] OF BOOL;
    END_VAR
    VAR
      Z, K, J, I, Item, Target, Src : INT;
      Ready : LWORD;
      D, V : LREAL;
      Sending, Receiving : ARRAY[1..40] OF BOOL;
      Blocked : BOOL;
    END_VAR
    Now := Tick; Completed := 0;
    (* positioners and external tag discovery, in zone order *)
    FOR Z := 1 TO NZ DO
      IF PItem[Z] <> 0 AND NOT HasItem(M := Present[Z], Item := PItem[Z]) THEN
        PItem[Z] := 0; PHasRem[Z] := FALSE; PHasLast[Z] := FALSE; PParked[Z] := FALSE; PParkTick[Z] := -1; PReleased[Z] := FALSE;
      END_IF;
      IF PItem[Z] = 0 THEN
        Ready := Seated[Z] AND Stopped[Z];
        IF BitCount(M := Ready) = 1 THEN
          PItem[Z] := FirstItem(M := Ready); PParked[Z] := TRUE; PParkTick[Z] := Tick;
        ELSIF BitCount(M := Approach[Z]) = 1 THEN
          PItem[Z] := FirstItem(M := Approach[Z]); PRem[Z] := Anchor; PHasRem[Z] := TRUE;
        END_IF;
      END_IF;
      IF PItem[Z] <> 0 THEN
        IF PHasLast[Z] AND PHasRem[Z] AND NOT PReleased[Z] THEN
          D := Encoder[Z] - PLast[Z];
          IF D > 0.0 THEN PRem[Z] := PRem[Z] - D; ELSE PRem[Z] := PRem[Z] - 0.0; END_IF;
        END_IF;
        IF NOT PReleased[Z] AND HasItem(M := Seated[Z], Item := PItem[Z]) AND HasItem(M := Stopped[Z], Item := PItem[Z]) THEN
          IF NOT PParked[Z] THEN PParkTick[Z] := Tick; END_IF;
          PParked[Z] := TRUE;
        END_IF;
        PLast[Z] := Encoder[Z]; PHasLast[Z] := TRUE;
      END_IF;
      IF External[Z] THEN
        FOR I := 1 TO 64 DO
          IF HasItem(M := Fully[Z], Item := I) AND LocZone[I] = 0 THEN LocZone[I] := Z; END_IF;
        END_FOR;
      END_IF;
    END_FOR;
    (* receipts: a transfer completes when its item is fully inside the receiver (zero receipt delay) *)
    K := 1;
    WHILE K <= NActive DO
      IF HasItem(M := Fully[AReceiver[K]], Item := AItem[K]) THEN
        LocZone[AItem[K]] := AReceiver[K];
        FOR J := K TO NActive - 1 DO
          ATid[J] := ATid[J + 1]; AItem[J] := AItem[J + 1]; ASender[J] := ASender[J + 1];
          AReceiver[J] := AReceiver[J + 1]; ASpeed[J] := ASpeed[J + 1];
        END_FOR;
        NActive := NActive - 1; Completed := Completed + 1;
      ELSE
        K := K + 1;
      END_IF;
    END_WHILE;
    FOR Z := 1 TO NZ DO Sending[Z] := FALSE; Receiving[Z] := FALSE; END_FOR;
    FOR K := 1 TO NActive DO Sending[ASender[K]] := TRUE; Receiving[AReceiver[K]] := TRUE; END_FOR;
    (* releases, in reverse declared order *)
    FOR J := NZ TO 1 BY -1 DO
      Src := Order[J]; Item := PItem[Src];
      Blocked := Item = 0;
      IF NOT Blocked THEN
        IF PParked[Src] AND PParkTick[Src] >= 0 AND Tick - PParkTick[Src] >= Hold[Src] THEN Blocked := FALSE; ELSE Blocked := TRUE; END_IF;
        IF LocZone[Item] <> Src OR Sending[Src] OR Receiving[Src] THEN Blocked := TRUE; END_IF;
      END_IF;
      IF NOT Blocked THEN Blocked := NOT Permit[Src]; END_IF;
      IF NOT Blocked THEN
        Target := NextZ[Src];
        IF Target = 0 THEN Blocked := TRUE;
        ELSIF NOT Available[Target] THEN Blocked := TRUE;
        ELSIF Present[Target] <> LWORD#0 THEN Blocked := TRUE;
        ELSIF Sending[Target] OR Receiving[Target] THEN Blocked := TRUE; END_IF;
      END_IF;
      IF NOT Blocked THEN
        IF NActive < 32 THEN
          TransferCount := TransferCount + 1; NActive := NActive + 1;
          ATid[NActive] := TransferCount; AItem[NActive] := Item; ASender[NActive] := Src; AReceiver[NActive] := Target;
          IF Speed[Src] <= Speed[Target] THEN ASpeed[NActive] := Speed[Src]; ELSE ASpeed[NActive] := Speed[Target]; END_IF;
          PReleased[Src] := TRUE; PParked[Src] := FALSE;
          Sending[Src] := TRUE; Receiving[Target] := TRUE;
        ELSE
          Overflow := TRUE;
        END_IF;
      END_IF;
    END_FOR;
    (* commands *)
    FOR Z := 1 TO NZ DO Cmd[Z] := 0.0; END_FOR;
    FOR K := 1 TO NActive DO
      IF HasItem(M := Present[ASender[K]], Item := AItem[K]) AND ASpeed[K] > Cmd[ASender[K]] THEN Cmd[ASender[K]] := ASpeed[K]; END_IF;
      IF ASpeed[K] > Cmd[AReceiver[K]] THEN Cmd[AReceiver[K]] := ASpeed[K]; END_IF;
    END_FOR;
    FOR I := 1 TO 64 DO
      Z := LocZone[I];
      IF Z <> 0 AND NOT Active(Item := I) THEN
        IF HasItem(M := Present[Z], Item := I) AND NOT PParked[Z] AND Speed[Z] > Cmd[Z] THEN Cmd[Z] := Speed[Z]; END_IF;
      END_IF;
    END_FOR;
    FOR Z := 1 TO NZ DO
      IF BitCount(M := Present[Z]) > 1 THEN
        Cmd[Z] := 0.0;
      ELSIF NOT PReleased[Z] THEN
        IF PParked[Z] THEN
          Cmd[Z] := 0.0;
        ELSIF PHasRem[Z] THEN
          V := ABS(Belt[Z]);
          IF PRem[Z] <= V * V / (2.0 * Accel) + V * ScanS + 0.0002 THEN Cmd[Z] := 0.0; END_IF;
        END_IF;
      END_IF;
    END_FOR;
    (* HandlingDryChain: a started external robot pick holds its source belt *)
    FOR K := 1 TO NExt DO
      IF XState[K] = 1 THEN Cmd[XSource[K]] := 0.0; END_IF;
    END_FOR;
    Step := TRUE;
  END_METHOD
END_FUNCTION_BLOCK

(* Outbound receiving control (sub-phase R4b), ported line by line from sim/materialflow/receiving.py OutboundControl:
   the finite outbound zone transport (a Transport instance), the robot receiving reservations, the pending original-body
   deliveries with their stable receipt, the entry interlock, and the cell's sequenced request endpoint
   (reserve_original_body / commit_robot_delivery). Reasons are cell_plc REASONS codes. Routes: 1 GOOD, 2 REJECT. *)

FUNCTION_BLOCK Outbound
  VAR_OUTPUT
    T : Transport;
    Entry : ARRAY[1..2] OF INT;
    Now : LINT := 0;
    HasImages : BOOL := FALSE;
    LastEntryAvailable, LastEntryPresent, LastRobotClear : ARRAY[1..2] OF BOOL;
    Reported : ARRAY[1..2] OF INT;  (* robot book reported occupancy of each entry *)
    (* robot receiving reservations, one per original body: 0 none 1 RESERVED 2 IN_TRANSIT 3 EXPIRED_UNUSED 4 FAULT_HELD 5 CLAIMED *)
    RState : ARRAY[1..64] OF INT;
    RRoute : ARRAY[1..64] OF INT;
    RReadyUntil, RExpected : ARRAY[1..64] OF LINT;
    RDeparted : ARRAY[1..64] OF BOOL;
    (* pending deliveries, in insertion order; S1 W4: a slot's entries are retired when the slot is bound again *)
    NPending : INT := 0;
    PdItem, PdRoute : ARRAY[1..64] OF INT;
    PdGross : ARRAY[1..64] OF LREAL;
    PdReceivedTick, PdStable : ARRAY[1..64] OF LINT;
    LastSeq : INT := 0;
    Overflow : BOOL := FALSE;
    (* S0-6P: per-route request for reconciliation of a held delivery (item index, 0 none); the decision is Python's
       ReceiverReservations.reconcile_held on a native witness, applied through Reconcile. RState 6 RECONCILED_RECEIVED,
       7 RECONCILED_DIVERTED. *)
    RecReq : ARRAY[1..2] OF INT;
    RecAck : INT := 0;
    RecReason : INT := 0;
    (* S1 W1 (opt-in by boundary_collection, receiving.py _collect / set_collection / dock_full): the last zone of each
       route is the testbed boundary. A body resting there for rest_s is requested for external collection (ColReq, one
       per route); it is recorded shipped only once no zone image shows it. RestItem/RestStart time the resting body
       (RestItem 0 none). Paused stops new requests; an issued request stays issued. LastPresent is the last zone image. *)
    LastPresent : ARRAY[1..40] OF BOOL;
    ColReq, RestItem : ARRAY[1..2] OF INT;
    RestStart : ARRAY[1..2] OF LINT;
    NShipped : INT := 0;
    Paused : BOOL := FALSE;
    DockRefusals : INT := 0;
    (* S1 W4: slots shipped at the boundary in this step (freed by the program after the step) *)
    ShipN : INT := 0;
    ShipSlot : ARRAY[1..2] OF INT;
  END_VAR

  METHOD PUBLIC Configure : BOOL
    VAR_INPUT
      Count, EntryGood, EntryReject : INT;
      AnchorM, AccelM, Scan : LREAL;
    END_VAR
    T.Configure(Count := Count, AnchorM := AnchorM, AccelM := AccelM, Scan := Scan);
    Entry[1] := EntryGood; Entry[2] := EntryReject;
    Configure := TRUE;
  END_METHOD

  METHOD PUBLIC Zone : BOOL
    VAR_INPUT
      Z, OrderPos, NextZone : INT;
      SpeedLimit : LREAL;
      HoldTicks : LINT;
      ExternalSource : BOOL;
    END_VAR
    T.Zone(Z := Z, OrderPos := OrderPos, NextZone := NextZone, SpeedLimit := SpeedLimit, HoldTicks := HoldTicks, ExternalSource := ExternalSource);
    Zone := TRUE;
  END_METHOD

  METHOD PUBLIC SetPause : BOOL
    (* receiving.py set_collection(NOT On) *)
    VAR_INPUT
      On : BOOL;
    END_VAR
    Paused := On;
    SetPause := TRUE;
  END_METHOD

  METHOD PUBLIC DockFull : BOOL
    (* all storage zones of the route hold a body (controller location or present in the last zone image) *)
    VAR_INPUT
      Route : INT;
    END_VAR
    VAR
      Z, K : INT;
      Held : BOOL;
    END_VAR
    DockFull := TRUE;
    FOR Z := Entry[Route] + 4 TO Entry[Route] + 8 - 1 DO
      Held := HasImages AND LastPresent[Z];
      FOR K := 1 TO 64 DO
        IF T.LocZone[K] = Z THEN Held := TRUE; END_IF;
      END_FOR;
      IF NOT Held THEN DockFull := FALSE; END_IF;
    END_FOR;
  END_METHOD

  METHOD PUBLIC Message : INT
    VAR_INPUT
      Seq, Op, Item, Route : INT;
      PayloadTick : LINT;
      Gross : LREAL;
    END_VAR
    VAR
      E, K : INT;
      Busy : BOOL;
    END_VAR
    IF Seq <> LastSeq + 1 THEN Message := 11; RETURN; END_IF;
    LastSeq := Seq;
    IF Route < 1 OR Route > 2 OR PayloadTick > Now OR Now - PayloadTick >= 600 THEN Message := 2; RETURN; END_IF;
    E := Entry[Route];
    IF Item < 1 OR Item > 64 THEN Message := 12; RETURN; END_IF;
    IF Op = 1 THEN
      IF NOT (Gross > 0.0) THEN Message := 3; RETURN; END_IF;
      IF NOT HasImages OR NOT LastEntryAvailable[Route] OR LastEntryPresent[Route] OR NOT LastRobotClear[Route] THEN Message := 4; RETURN; END_IF;
      IF T.LocZone[Item] <> 0 OR T.Active(Item := Item) THEN Message := 5; RETURN; END_IF;
      IF TRUE THEN
        IF DockFull(Route := Route) THEN DockRefusals := DockRefusals + 1; Message := 13; RETURN; END_IF;
      END_IF;
      Busy := FALSE;
      FOR K := 1 TO T.NActive DO
        IF T.ASender[K] = E OR T.AReceiver[K] = E THEN Busy := TRUE; END_IF;
      END_FOR;
      IF Busy THEN Message := 6; RETURN; END_IF;
      (* ReceiverReservations.reserve raises -> SequencedCommands: execution_uncertain *)
      IF Reported[Route] <> 0 OR RState[Item] <> 0 THEN Message := 12; RETURN; END_IF;
      FOR K := 1 TO 64 DO
        IF (RState[K] = 1 OR RState[K] = 2 OR RState[K] = 4) AND RRoute[K] = Route THEN Message := 12; RETURN; END_IF;
      END_FOR;
      IF NPending >= 64 THEN Overflow := TRUE; Message := 12; RETURN; END_IF;
      RState[Item] := 1; RRoute[Item] := Route; RDeparted[Item] := FALSE;
      RReadyUntil[Item] := Now + 600; RExpected[Item] := Now + 36000;
      NPending := NPending + 1; PdItem[NPending] := Item; PdRoute[NPending] := Route; PdGross[NPending] := Gross;
      PdReceivedTick[NPending] := -1; PdStable[NPending] := -1;
    ELSIF Op = 2 THEN
      K := 0;
      FOR E := 1 TO NPending DO
        IF PdItem[E] = Item THEN K := E; END_IF;
      END_FOR;
      IF K = 0 THEN Message := 12; RETURN; END_IF;
      IF PdRoute[K] <> Route THEN Message := 7; RETURN; END_IF;
      IF NOT RDeparted[Item] THEN
        IF RState[Item] <> 1 OR Now >= RReadyUntil[Item] THEN Message := 12; RETURN; END_IF;
        RState[Item] := 2; RDeparted[Item] := TRUE;
      END_IF;
    ELSE
      Message := 8; RETURN;
    END_IF;
    Message := 0;
  END_METHOD

  METHOD PUBLIC Reconcile : INT
    VAR_INPUT
      Seq, Item, Outcome : INT;
      Tick : LINT;
    END_VAR
    VAR
      K, P : INT;
    END_VAR
    IF Seq <> RecAck + 1 THEN RecReason := 11; Reconcile := 11; RETURN; END_IF;
    RecAck := Seq; RecReason := 12; Reconcile := 12;
    IF Item < 1 OR Item > 64 OR (Outcome <> 1 AND Outcome <> 2) THEN RETURN; END_IF;
    IF RState[Item] <> 4 THEN RETURN; END_IF;
    P := 0;
    FOR K := 1 TO NPending DO
      IF PdItem[K] = Item THEN P := K; END_IF;
    END_FOR;
    IF P = 0 THEN RETURN; END_IF;
    IF PdReceivedTick[P] >= 0 THEN RETURN; END_IF;
    IF Outcome = 1 THEN
      RState[Item] := 6; Reported[PdRoute[P]] := Item;
      T.SetLocation(Item := Item, Z := Entry[PdRoute[P]]); PdReceivedTick[P] := Tick;
    ELSE
      RState[Item] := 7;
    END_IF;
    RecReason := 0; Reconcile := 0;
  END_METHOD

  METHOD PUBLIC Holds : BOOL
    (* S1 W4: the slot is still tracked here (transport, an open reservation, a collection request or rest timer) *)
    VAR_INPUT
      Item : INT;
    END_VAR
    Holds := T.Holds(Item := Item) OR RState[Item] = 1 OR RState[Item] = 2 OR RState[Item] = 4
             OR ColReq[1] = Item OR ColReq[2] = Item OR RestItem[1] = Item OR RestItem[2] = Item;
  END_METHOD

  METHOD PUBLIC Retire : BOOL
    (* S1 W4: the slot is bound to a new body; its reservation, location and pending entries are retired *)
    VAR_INPUT
      Item : INT;
    END_VAR
    VAR
      K, J : INT;
    END_VAR
    RState[Item] := 0; RRoute[Item] := 0; RReadyUntil[Item] := 0; RExpected[Item] := 0; RDeparted[Item] := FALSE;
    T.Retire(Item := Item);
    K := 1;
    WHILE K <= NPending DO
      IF PdItem[K] = Item THEN
        FOR J := K TO NPending - 1 DO
          PdItem[J] := PdItem[J + 1]; PdRoute[J] := PdRoute[J + 1]; PdGross[J] := PdGross[J + 1];
          PdReceivedTick[J] := PdReceivedTick[J + 1]; PdStable[J] := PdStable[J + 1];
        END_FOR;
        PdItem[NPending] := 0; PdRoute[NPending] := 0; PdGross[NPending] := 0.0; PdReceivedTick[NPending] := 0; PdStable[NPending] := 0;
        NPending := NPending - 1;
      ELSE
        K := K + 1;
      END_IF;
    END_WHILE;
    Retire := TRUE;
  END_METHOD

  METHOD PUBLIC Collect : BOOL
    (* receiving.py _collect, after the transport step so the terminal positioner reflects this scan's image *)
    VAR_INPUT
      Tick : LINT;
      Present, Fully, Stopped : ARRAY[1..40] OF LWORD;
    END_VAR
    VAR
      R, Z, K, Item : INT;
      Seen, Resting : BOOL;
    END_VAR
    FOR R := 1 TO 2 DO
      Z := Entry[R] + 8 - 1;
      IF ColReq[R] <> 0 THEN
        Seen := FALSE;
        FOR K := 1 TO T.NZ DO
          IF HasItem(M := Present[K], Item := ColReq[R]) THEN Seen := TRUE; END_IF;
        END_FOR;
        IF NOT Seen THEN
          T.SetLocation(Item := ColReq[R], Z := 0); NShipped := NShipped + 1;
          ShipN := ShipN + 1; ShipSlot[ShipN] := ColReq[R];
          ColReq[R] := 0; RestItem[R] := 0; RestStart[R] := 0;
        END_IF;
      ELSE
        Item := T.PItem[Z];
        Resting := Item <> 0;
        IF Resting THEN
          Resting := T.PParked[Z] AND T.LocZone[Item] = Z AND HasItem(M := Fully[Z], Item := Item)
                     AND HasItem(M := Stopped[Z], Item := Item) AND BitCount(M := Present[Z]) = 1 AND NOT T.ZoneBusy(Z := Z);
        END_IF;
        IF NOT Resting THEN
          RestItem[R] := 0; RestStart[R] := 0;
        ELSE
          IF RestItem[R] <> Item THEN RestItem[R] := Item; RestStart[R] := Tick; END_IF;
          IF NOT Paused AND Tick - RestStart[R] >= 36000 THEN ColReq[R] := Item; END_IF;
        END_IF;
      END_IF;
    END_FOR;
    Collect := TRUE;
  END_METHOD

  METHOD PUBLIC Step : BOOL
    VAR_INPUT
      Tick : LINT;
      Present, Fully, Approach, Seated, Stopped : ARRAY[1..40] OF LWORD;
      Encoder, Belt : ARRAY[1..40] OF LREAL;
      Available : ARRAY[1..40] OF BOOL;
      ETag : ARRAY[1..2] OF INT;
      ELoad : ARRAY[1..2] OF LREAL;
      ERobotClear, EReleased, EStopped : ARRAY[1..2] OF BOOL;
    END_VAR
    VAR
      R, K, Item, E : INT;
      Received, Hold : BOOL;
      Permit : ARRAY[1..40] OF BOOL;
    END_VAR
    Now := Tick; HasImages := TRUE; ShipN := 0;
    FOR K := 1 TO T.NZ DO LastPresent[K] := Present[K] <> LWORD#0; END_FOR;
    FOR R := 1 TO 2 DO
      LastEntryAvailable[R] := Available[Entry[R]]; LastEntryPresent[R] := Present[Entry[R]] <> LWORD#0;
      LastRobotClear[R] := ERobotClear[R]; Reported[R] := ETag[R];
    END_FOR;
    (* robot_book.advance_timeouts *)
    FOR K := 1 TO 64 DO
      IF RState[K] = 1 AND Tick >= RReadyUntil[K] THEN RState[K] := 3;
      ELSIF RState[K] = 2 AND Tick > RExpected[K] THEN RState[K] := 4; END_IF;
    END_FOR;
    (* stable supported receipt of each pending delivery *)
    FOR K := 1 TO NPending DO
      Item := PdItem[K];
      IF (RState[Item] = 2 OR RState[Item] = 4) AND PdReceivedTick[K] < 0 THEN
        R := PdRoute[K]; E := Entry[R];
        Received := ETag[R] = Item AND HasItem(M := Fully[E], Item := Item)
                    AND ELoad[R] >= 0.8 * PdGross[K] AND ERobotClear[R] AND EReleased[R] AND EStopped[R];
        IF Received THEN
          IF PdStable[K] < 0 THEN PdStable[K] := Tick; END_IF;
        ELSE
          PdStable[K] := -1;
        END_IF;
        IF PdStable[K] >= 0 AND Tick - PdStable[K] >= 180 THEN
          RState[Item] := 5; Reported[R] := Item;
          T.SetLocation(Item := Item, Z := E); PdReceivedTick[K] := Tick;
        END_IF;
      END_IF;
    END_FOR;
    FOR K := 1 TO 40 DO Permit[K] := TRUE; END_FOR;
    FOR R := 1 TO 2 DO Permit[Entry[R]] := ERobotClear[R]; END_FOR;
    T.Step(Tick := Tick, Present := Present, Fully := Fully, Approach := Approach, Seated := Seated, Stopped := Stopped,
           Encoder := Encoder, Belt := Belt, Available := Available, Permit := Permit);
    IF TRUE THEN Collect(Tick := Tick, Present := Present, Fully := Fully, Stopped := Stopped); END_IF;
    (* no transport while a robot may still support or occupy the entry *)
    FOR R := 1 TO 2 DO
      Hold := NOT ERobotClear[R];
      FOR K := 1 TO NPending DO
        IF PdRoute[K] = R AND (RState[PdItem[K]] = 1 OR RState[PdItem[K]] = 2 OR RState[PdItem[K]] = 4) THEN Hold := TRUE; END_IF;
      END_FOR;
      IF Hold THEN T.ZeroCommand(Z := Entry[R]); END_IF;
    END_FOR;
    (* S0-6P: request reconciliation of a delivery held past its deadline without a receipt *)
    RecReq[1] := 0; RecReq[2] := 0;
    FOR K := 1 TO NPending DO
      Item := PdItem[K];
      IF RState[Item] = 4 AND PdReceivedTick[K] < 0 THEN RecReq[PdRoute[K]] := Item; END_IF;
    END_FOR;
    Step := TRUE;
  END_METHOD
END_FUNCTION_BLOCK

(* The dry-line PLC program (sub-phase R4): one official OpenPLC runtime, three transaction blocks.
     Block 1 (C, 0.05 s): outbound receiving control, then the R2 robot-cell supervisor (statements lifted verbatim
                          from plc/robot_cell/RobotCellControl.st.in by setup/gen_dry_plc.py), then the cell's
                          inbound and outbound messages, delivered to this program's own endpoints.
     Block 2 (K, 0.05 s): both cappers, with the driver's exit-beam tag hold.
     Block 3 (S, 0.1 s):  capper and PICK availability, weighers, fillers (with the feed interlock), the inbound
                          zone transport.
   Each block has its own tick check; a missing or repeated block tick latches the safe state for the whole program.
   S1 W4: body identities are recycled slots of an IdTable, checked by an identity gate at the start of each block.
   Generated sections are marked {{...}}; the generator refuses any unresolved placeholder. *)

FUNCTION_BLOCK IdTable
  (* S1 W4: recycled identity slots. Code[S] is the current or last occupant of slot S (0 never bound); Bound has bit S-1
     set while S is bound. Pre-placed bodies are bound at configuration (lane A then lane B: slot = the old dense index);
     a boundary entry binds the lowest free slot; shipment or an exit frees it. An unknown code is a fault, never an
     alias. Mirrored by sim/materialflow/dry_plc.py SlotTable. *)
  VAR_OUTPUT
    Code : ARRAY[1..64] OF INT;
    Bound : LWORD := LWORD#0;
    NBinds : INT := 0;
    NFrees : INT := 0;
    BindSlot : ARRAY[1..2] OF INT;
    Fault : INT := 0;
    FaultCode : INT := 0;
  END_VAR

  METHOD PUBLIC Configure : BOOL
    VAR_INPUT
      PerLane : INT;
    END_VAR
    VAR
      K : INT;
    END_VAR
    FOR K := 1 TO 2 * PerLane DO
      Code[K] := ((K - 1) / PerLane + 1) * 1000 + (K - 1) MOD PerLane + 1;
      Bound := Bound OR SHL(LWORD#1, K - 1);
    END_FOR;
    Configure := TRUE;
  END_METHOD

  METHOD PUBLIC IsBound : BOOL
    VAR_INPUT
      Slot : INT;
    END_VAR
    IF Slot < 1 OR Slot > 64 THEN IsBound := FALSE; ELSE IsBound := (SHR(Bound, Slot - 1) AND LWORD#1) <> LWORD#0; END_IF;
  END_METHOD

  METHOD PUBLIC SlotOf : INT
    (* the slot that currently binds C, else 0 *)
    VAR_INPUT
      C : INT;
    END_VAR
    VAR
      K : INT;
    END_VAR
    SlotOf := 0;
    IF C > 0 THEN
      FOR K := 64 TO 1 BY -1 DO
        IF Code[K] = C AND IsBound(Slot := K) THEN SlotOf := K; END_IF;
      END_FOR;
    END_IF;
  END_METHOD

  METHOD PUBLIC Known : BOOL
    (* a body-code word is admissible: 0 (none) or a bound code *)
    VAR_INPUT
      C : INT;
    END_VAR
    Known := C = 0;
    IF NOT Known THEN Known := SlotOf(C := C) <> 0; END_IF;
  END_METHOD

  METHOD PUBLIC CodeOf : INT
    (* the current or last occupant of a slot *)
    VAR_INPUT
      Slot : INT;
    END_VAR
    IF Slot < 1 OR Slot > 64 THEN CodeOf := 0; ELSE CodeOf := Code[Slot]; END_IF;
  END_METHOD

  METHOD PUBLIC Bind : INT
    (* the bound slot, or -3 bind_refused (not a body code of the lane, or already bound), -2 slots_exhausted *)
    VAR_INPUT
      Lane, C : INT;
    END_VAR
    VAR
      K, S : INT;
    END_VAR
    IF C < Lane * 1000 + 1 OR C > Lane * 1000 + 999 THEN Bind := -3; RETURN; END_IF;
    IF SlotOf(C := C) <> 0 THEN Bind := -3; RETURN; END_IF;
    S := 0;
    FOR K := 64 TO 1 BY -1 DO
      IF NOT IsBound(Slot := K) THEN S := K; END_IF;
    END_FOR;
    IF S = 0 THEN Bind := -2; RETURN; END_IF;
    Code[S] := C; Bound := Bound OR SHL(LWORD#1, S - 1);
    NBinds := NBinds + 1; BindSlot[Lane] := S;
    Bind := S;
  END_METHOD

  METHOD PUBLIC Free : BOOL
    VAR_INPUT
      Slot : INT;
    END_VAR
    Free := IsBound(Slot := Slot);
    IF Free THEN Bound := Bound AND NOT SHL(LWORD#1, Slot - 1); NFrees := NFrees + 1; END_IF;
  END_METHOD

  METHOD PUBLIC Fail : BOOL
    (* the first fault is kept *)
    VAR_INPUT
      F, V : INT;
    END_VAR
    IF Fault = 0 THEN Fault := F; FaultCode := V; END_IF;
    Fail := TRUE;
  END_METHOD
END_FUNCTION_BLOCK

(* IEC 61131-3 port of the wet-line recipe controller (sim/materialflow/recipe_plc.py), the per-line dosing
   sequencer (sim/materialflow/fill_sequencer.py) and the runner's per-batch filling hold
   (setup/run_native_recipe.py), executed by the pinned official OpenPLC Runtime v4.

   Scope: the steady-local filling plants (thermal line with CIP drain and receiver dosing heads), one or two lines.
   Req/Ack identify I/O transactions; SimTick (0.1 s) is the only time base. A wall-clock scan without a new Req
   changes nothing. Measurements arrive as signed 64-bit fixed point with 2^-40 resolution; commands leave as
   per-mille words (0, 800, 1000). Local plant protections are not part of this program. Floating-point
   expressions keep the Python evaluation order so that both implementations can be compared tick by tick. *)

FUNCTION_BLOCK LineRecipe
  VAR_INPUT
    Line : INT;
    Steps : ARRAY[1..4] OF INT;  (* 1 = R1, 2 = R2, 3 = CIP, 0 = end of programme *)
    StartS : LREAL;
  END_VAR
  VAR_OUTPUT
    Phase : INT := 0;  (* 0 wait 1 water 2 stock 3 mix 4 transfer 5 heat 6 hold 7 cool 8 release 9 done
                          10 cip_fill 11 cip_transfer 12 cip_heat 13 cip_circulate 14 cip_drain *)
    StepNo : INT := 0;  (* zero-based programme index, as in the Python log *)
    Released : INT := 0;
    Accepted : WORD := 0;  (* bit k: programme step k accepted *)
    Rinse : INT := 0;
    WaterInlet, StockInlet, Recirculate, ToReactor, HotJacket, ColdJacket, ToBuffer, ToWaste, ToReceiver : LREAL := 0.0;
    DOpen : BOOL := FALSE;
    DStalls : INT := 0;
    NTrans : INT := 0;  (* transitions entered during this transaction *)
    TransTo : ARRAY[1..4] OF INT;
    TransStep : ARRAY[1..4] OF INT;
    Overflow : BOOL := FALSE;
    Charges : INT := 0;
    PlannedShare, HeelD, BatchB : LREAL := 0.0;
    Since, HoldS, HeelShare, DownstreamShare, StockTarget : LREAL := 0.0;
    RHeldNow : BOOL := FALSE;  (* W3b: at the release point and held this scan *)
    RHeldEpisodes : INT := 0;  (* W3b: releases held for at least one scan *)
    RHeelKg : LREAL := 0.0;  (* W3b: buffer + receiver at the last cool -> release *)
    PHeldNow : BOOL := FALSE;  (* W5: at the release point and held by the planned stop this scan *)
  END_VAR
  VAR
    RinseStartKg, MarkT, MarkV, DMarkT, DMarkB, DStalledAt : LREAL := 0.0;
    DStalledSet : BOOL := FALSE;
    Tn, Mix, Reactor, Buffer, F1, F2, Receiver, TR : LREAL;
    Hold : BOOL;
    RHold, RMode, RHeldSeen : BOOL;
    PHold : BOOL;
    BatchKg, Share, SetpointK, HoldTargetS, ReleaseK : LREAL;
    Recipe, Again, Done, Ph : INT;
    Hot, Cold, WaterTarget : LREAL;
  END_VAR

  METHOD PUBLIC Enter : BOOL
    VAR_INPUT
      ToPhase : INT;
    END_VAR
    IF NTrans < 4 THEN
      NTrans := NTrans + 1;
      TransTo[NTrans] := ToPhase;
      TransStep[NTrans] := StepNo;
    ELSE
      Overflow := TRUE;
    END_IF;
    Phase := ToPhase;
    Since := Tn;
    Enter := TRUE;
  END_METHOD

  METHOD PUBLIC CurrentRecipe : INT
    IF StepNo < 4 THEN
      CurrentRecipe := Steps[StepNo + 1];
    ELSE
      CurrentRecipe := 0;
    END_IF;
  END_METHOD

  METHOD PUBLIC LoadRecipe : BOOL
    IF Recipe = 1 THEN
      BatchKg := 20.0; Share := 0.3; SetpointK := 328.15; HoldTargetS := 180.0; ReleaseK := 309.15;
    ELSE
      BatchKg := 18.0; Share := 0.6; SetpointK := 333.15; HoldTargetS := 240.0; ReleaseK := 309.15;
    END_IF;
    LoadRecipe := TRUE;
  END_METHOD

  METHOD PUBLIC SetLine : BOOL
    VAR_INPUT
      OnWater, OnStock, OnRecirculate, OnReactor, OnHot, OnCold, OnBuffer, OnWaste : LREAL;
    END_VAR
    WaterInlet := OnWater; StockInlet := OnStock; Recirculate := OnRecirculate; ToReactor := OnReactor;
    HotJacket := OnHot; ColdJacket := OnCold; ToBuffer := OnBuffer; ToWaste := OnWaste;
    SetLine := TRUE;
  END_METHOD

  METHOD PUBLIC NextStep : BOOL
    StepNo := StepNo + 1; HoldS := 0.0; Rinse := 0;
    IF CurrentRecipe() <> 0 THEN
      Enter(ToPhase := 0);
    ELSE
      Enter(ToPhase := 9);
    END_IF;
    NextStep := TRUE;
  END_METHOD

  METHOD PUBLIC CheckTransfer : BOOL
    VAR_INPUT
      AfterPhase : INT;
    END_VAR
    IF Tn - MarkT >= 60.0 THEN
      IF MarkV - Mix < 0.05 AND Tn - Since >= 60.0 THEN
        Enter(ToPhase := AfterPhase);
      END_IF;
      MarkT := Tn; MarkV := Mix;
    END_IF;
    IF (Phase = 4 OR Phase = 11) AND Mix < 1.8 THEN
      Enter(ToPhase := AfterPhase);
    END_IF;
    CheckTransfer := TRUE;
  END_METHOD

  METHOD PUBLIC StepCip : BOOL
    VAR
      OnW, OnR : LREAL;
    END_VAR
    Done := 0;
    IF Phase = 0 AND NOT PHold THEN  (* W5: no CIP start during a planned stop *)
      Rinse := 1; RinseStartKg := Mix; Enter(ToPhase := 10);
    END_IF;
    IF Phase = 10 AND Mix >= RinseStartKg + 4.0 THEN
      Enter(ToPhase := 11); MarkT := Tn; MarkV := Mix;
    END_IF;
    IF Phase = 11 THEN
      IF Rinse = 1 THEN CheckTransfer(AfterPhase := 12); ELSE CheckTransfer(AfterPhase := 14); END_IF;
    END_IF;
    IF Phase = 12 AND TR >= 318.15 THEN
      Enter(ToPhase := 13);
    END_IF;
    IF Phase = 13 AND Tn - Since >= 60.0 THEN
      Enter(ToPhase := 14);
    END_IF;
    IF Phase = 14 AND Reactor <= 0.6 THEN
      IF Rinse < 3 THEN
        Rinse := Rinse + 1; RinseStartKg := Mix; Enter(ToPhase := 10);
      ELSE
        HeelShare := 0.0;
        Accepted := Accepted OR SHL(WORD#1, StepNo);
        NextStep();
        SetLine(OnWater := 0.0, OnStock := 0.0, OnRecirculate := 0.0, OnReactor := 0.0, OnHot := 0.0, OnCold := 0.0, OnBuffer := 0.0, OnWaste := 0.0);
        Done := 1;
      END_IF;
    END_IF;
    IF Done = 0 THEN
      OnW := 0.0; OnR := 0.0;
      IF Phase = 10 THEN
        OnW := 1.0;
        IF Mix > 4.0 THEN OnR := 1.0; END_IF;
      END_IF;
      SetLine(OnWater := OnW, OnStock := 0.0, OnRecirculate := OnR, OnReactor := SEL(Phase = 11, 0.0, 1.0),
              OnHot := SEL(Phase = 12, 0.0, 1.0), OnCold := 0.0, OnBuffer := 0.0, OnWaste := SEL(Phase = 14, 0.0, 1.0));
    END_IF;
    StepCip := TRUE;
  END_METHOD

  METHOD PUBLIC StepLine : BOOL
    VAR
      OnW, OnS, OnRc, OnRe, OnH, OnC, OnB : LREAL;
      PlanShare : LREAL;
    END_VAR
    Again := 1;
    WHILE Again = 1 DO
      Again := 0;
      Recipe := CurrentRecipe();
      IF Recipe = 0 THEN
        SetLine(OnWater := 0.0, OnStock := 0.0, OnRecirculate := 0.0, OnReactor := 0.0, OnHot := 0.0, OnCold := 0.0, OnBuffer := 0.0, OnWaste := 0.0);
      ELSIF Recipe = 3 THEN
        StepCip();
      ELSE
        LoadRecipe();
        Done := 0;
        IF Phase = 0 AND Tn >= StartS AND NOT Hold AND NOT PHold THEN  (* W5: no charge during a planned stop *)
          (* Heel-aware charging with the downstream-heel plan of the filling plants. *)
          HeelD := Buffer + Receiver;
          IF RMode AND Released > 0 THEN HeelD := 1.75; END_IF;  (* W3b: declared planning heel (heel-compensated blend) *)
          BatchB := BatchKg + Reactor - 1.8 - 1.0;
          PlanShare := Share + (Share - DownstreamShare) * HeelD / BatchB;
          PlannedShare := PlanShare;
          Charges := Charges + 1;
          StockTarget := MIN(MAX(PlanShare * (BatchKg + Reactor) - HeelShare * (Mix + Reactor), 0.0), BatchKg - Mix);
          Enter(ToPhase := 1);
        END_IF;
        WaterTarget := BatchKg - StockTarget;
        IF Phase = 1 AND Mix >= WaterTarget THEN Enter(ToPhase := 2); END_IF;
        IF Phase = 2 AND Mix >= BatchKg THEN Enter(ToPhase := 3); END_IF;
        IF Phase = 3 AND Tn - Since >= 120.0 AND ABS(F1 - F2) < 3.0E-8 THEN
          Enter(ToPhase := 4); MarkT := Tn; MarkV := Mix;
        END_IF;
        IF Phase = 4 THEN CheckTransfer(AfterPhase := 5); END_IF;
        IF Phase = 5 AND TR >= SetpointK - 1.5 THEN Enter(ToPhase := 6); END_IF;
        IF Phase = 6 THEN
          IF ABS(TR - SetpointK) <= 1.0 THEN HoldS := HoldS + 0.1; END_IF;
          IF HoldS >= HoldTargetS THEN
            Enter(ToPhase := 7);
            Accepted := Accepted OR SHL(WORD#1, StepNo);
          END_IF;
        END_IF;
        IF Phase = 7 AND TR <= ReleaseK THEN
          IF RHold OR PHold THEN  (* W3b: until the receiver has drained; W5: until the planned stop resumes *)
            IF PHold THEN PHeldNow := TRUE; END_IF;
            IF RHold THEN RHeldNow := TRUE; RHeldSeen := TRUE; END_IF;
          ELSE
            IF RHeldSeen THEN RHeldEpisodes := RHeldEpisodes + 1; END_IF;
            RHeldSeen := FALSE; RHeelKg := Buffer + Receiver;
            Enter(ToPhase := 8);
          END_IF;
        END_IF;
        IF Phase = 8 AND Reactor <= 1.0 THEN
          HeelShare := Share; DownstreamShare := Share; Released := Released + 1;
          NextStep();
          Again := 1;
          Done := 1;
        END_IF;
        IF Done = 0 THEN
          Ph := Phase;
          OnW := 0.0; OnS := 0.0; OnRc := 0.0; OnRe := 0.0; OnH := 0.0; OnC := 0.0; OnB := 0.0;
          IF Ph = 1 THEN OnW := 1.0; END_IF;
          IF Ph = 2 THEN OnS := 1.0; END_IF;
          IF (Ph = 1 OR Ph = 2 OR Ph = 3) AND Mix > 4.0 THEN OnRc := 1.0; END_IF;
          IF Ph = 4 THEN OnRe := 1.0; END_IF;
          IF Ph = 5 THEN
            OnH := 1.0;
          ELSIF Ph = 6 THEN
            (* Split range with a dead band: heat below sp - 0.5 K, cool above sp + 0.5 K, both closed in between. *)
            Hot := HotJacket; Cold := ColdJacket;
            IF TR < SetpointK - 0.5 THEN
              Hot := 1.0; Cold := 0.0;
            ELSIF TR > SetpointK + 0.5 THEN
              Hot := 0.0; Cold := 1.0;
            ELSIF ABS(TR - SetpointK) <= 0.5 * 0.5 THEN
              Hot := 0.0; Cold := 0.0;
            END_IF;
            OnH := Hot; OnC := Cold;
          ELSIF Ph = 7 THEN
            OnC := 1.0;
          END_IF;
          IF Ph = 8 AND Buffer < 10.0 THEN OnB := 1.0; END_IF;
          SetLine(OnWater := OnW, OnStock := OnS, OnRecirculate := OnRc, OnReactor := OnRe, OnHot := OnH, OnCold := OnC,
                  OnBuffer := OnB, OnWaste := 0.0);
        END_IF;
      END_IF;
    END_WHILE;
    StepLine := TRUE;
  END_METHOD

  METHOD PUBLIC StepDischarge : BOOL
    (* Buffer -> receiver whenever product is buffered; close a gravity-equalised (stalled) discharge. *)
    IF NOT DOpen AND Buffer >= 2.0 AND (NOT DStalledSet OR Buffer >= DStalledAt + 1.0) THEN
      DOpen := TRUE; DMarkT := Tn; DMarkB := Buffer; DStalledSet := FALSE;
    ELSIF DOpen THEN
      IF Buffer < 0.5 THEN
        DOpen := FALSE;
      ELSIF Tn - DMarkT >= 60.0 THEN
        IF ToBuffer <> 0.0 THEN
          DMarkT := Tn; DMarkB := Buffer;
        ELSIF DMarkB - Buffer < 0.02 THEN
          DOpen := FALSE; DStalledAt := Buffer; DStalledSet := TRUE; DStalls := DStalls + 1;
        ELSE
          DMarkT := Tn; DMarkB := Buffer;
        END_IF;
      END_IF;
    END_IF;
    IF DOpen THEN ToReceiver := 1.0; ELSE ToReceiver := 0.0; END_IF;
    StepDischarge := TRUE;
  END_METHOD

  METHOD PUBLIC Scan : BOOL
    VAR_INPUT
      Now, MixKg, ReactorKg, BufferKg, Fraction1, Fraction2, ReceiverKg, ReactorK : LREAL;
      DownstreamHold : BOOL;
      PStopHold : BOOL;  (* W5; declared in call order: STruC++ passes named arguments by position *)
      ReleaseHold, ReleaseHoldMode : BOOL;
    END_VAR
    Tn := Now; Mix := MixKg; Reactor := ReactorKg; Buffer := BufferKg; F1 := Fraction1; F2 := Fraction2;
    Receiver := ReceiverKg; TR := ReactorK; Hold := DownstreamHold;
    RHold := ReleaseHold; RMode := ReleaseHoldMode; RHeldNow := FALSE;
    PHold := PStopHold; PHeldNow := FALSE;
    StepLine();
    StepDischarge();
    Scan := TRUE;
  END_METHOD
END_FUNCTION_BLOCK


FUNCTION_BLOCK FillLane
  VAR_OUTPUT
    State : INT := 0;  (* 0 index 1 wait 2 fill 3 tail *)
    Primed : BOOL := TRUE;
    Fill : LREAL := 0.0;
    Dones : INT := 0;  (* completed packages and purges, cumulative *)
    Opens : INT := 0;
    LastKind : INT := 0;  (* 1 package, 2 purge *)
    LastRejected : BOOL := FALSE;
    LastOpenTick : LINT := 0;
    LastReportedKg : LREAL := 0.0;
    Since, StartKg, Filtered, LastKg, LastMove : LREAL := 0.0;
    Stalled : BOOL := FALSE;
  END_VAR
  VAR
    OpenTick : LINT := 0;
  END_VAR

  METHOD PUBLIC Arm : BOOL
    VAR_INPUT
      Purge : BOOL;
    END_VAR
    Primed := NOT Purge;
    Arm := TRUE;
  END_METHOD

  (* Index and wait; returns TRUE when the lane is waiting and may open. *)
  METHOD PUBLIC Index : BOOL
    VAR_INPUT
      Now : LREAL;
    END_VAR
    IF State = 0 AND Now - Since >= 3.0 THEN State := 1; Since := Now; END_IF;
    Index := State = 1;
  END_METHOD

  METHOD PUBLIC Open : BOOL
    VAR_INPUT
      Now, Total : LREAL;
      Tick : LINT;
    END_VAR
    State := 2; Since := Now; StartKg := Total; Filtered := 0.0; LastKg := Total; LastMove := Now;
    OpenTick := Tick; Opens := Opens + 1;
    Open := TRUE;
  END_METHOD

  METHOD PUBLIC Run : BOOL
    VAR_INPUT
      Now, Total : LREAL;
    END_VAR
    VAR
      CloseAt : LREAL;
    END_VAR
    IF State = 2 THEN
      Filtered := Filtered + ((Total - StartKg) - Filtered) * 0.3934693402873666;
      IF Total > LastKg + 1.0E-6 THEN LastKg := Total; LastMove := Now; END_IF;
      IF Primed THEN CloseAt := 0.99; ELSE CloseAt := 0.25; END_IF;
      IF Filtered >= CloseAt THEN
        State := 3; Since := Now;
      ELSIF Now - LastMove >= 5.0 THEN
        State := 3; Since := Now; Stalled := TRUE;
      END_IF;
    END_IF;
    IF State = 3 THEN
      IF Total > LastKg + 1.0E-6 THEN LastKg := Total; LastMove := Now; END_IF;
      IF Now - LastMove >= 0.5 THEN
        LastRejected := Stalled; Stalled := FALSE;
        LastOpenTick := OpenTick; LastReportedKg := Total - StartKg;
        IF Primed THEN
          LastKind := 1;
        ELSE
          LastKind := 2; Primed := NOT LastRejected;
        END_IF;
        Dones := Dones + 1;
        State := 0; Since := Now;
      END_IF;
    END_IF;
    IF State = 2 THEN Fill := 1.0; ELSE Fill := 0.0; END_IF;
    Run := TRUE;
  END_METHOD
END_FUNCTION_BLOCK


FUNCTION_BLOCK DoseGrant
  (* C2: a dry filler's feed request, granted by the wet line from the receiver and metered from the head totaliser. *)
  VAR_INPUT
    Request, LineOpen, OtherDosing : BOOL;
    Now, Total, ReceiverKg : LREAL;
    Tick : LINT;
  END_VAR
  VAR_OUTPUT
    State : INT := 1;  (* 1 idle, 2 dose (head open), 3 wait (requested, not granted), 4 tail *)
    Fill : LREAL := 0.0;
    Dones : INT := 0;
    LastOpenTick : LINT := 0;
    LastReportedKg : LREAL := 0.0;
    StartKg, LastKg, LastMove : LREAL := 0.0;
  END_VAR
  VAR
    OpenTick : LINT := 0;
  END_VAR
  IF State = 4 THEN
    IF Total > LastKg + 1.0E-6 THEN LastKg := Total; LastMove := Now; END_IF;
    IF Now - LastMove >= 0.5 THEN
      LastOpenTick := OpenTick; LastReportedKg := Total - StartKg; Dones := Dones + 1; State := 1;
    END_IF;
  END_IF;
  IF State = 2 AND NOT Request THEN State := 4; LastKg := Total; LastMove := Now; END_IF;
  IF State = 3 AND NOT Request THEN State := 1; END_IF;
  IF (State = 1 OR State = 3) AND Request THEN
    IF LineOpen AND ReceiverKg >= 0.74775 + 1.0 * INT_TO_LREAL(SEL(OtherDosing, 0, 1) + 1) + 0.25 THEN
      State := 2; StartKg := Total; OpenTick := Tick;
    ELSE
      State := 3;
    END_IF;
  END_IF;
  IF State = 2 THEN Fill := 1.0; ELSE Fill := 0.0; END_IF;
END_FUNCTION_BLOCK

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

PROGRAM PlantControl
VAR
  C_Collector : StartupCollector;
  C_Valid, C_Allow, C_Dry, C_Fill : BOOL;
  C_inFlags AT %IW605 : UINT;
  C_inActive, C_inIndexed, C_inHome : UINT;
  C_inCupG AT %IW606 : UINT;
  C_inDrawG AT %IW607 : UINT;
  C_inUp AT %IW608 : UINT;
  C_inHigh AT %IW609 : UINT;
  C_inAvailable AT %IW610 : UINT;
  C_inLow AT %IW611 : UINT;
  C_inFault AT %IW612 : UINT;
  C_inQuiet AT %IW613 : UINT;
  C_inEcho AT %IW614 : UINT;
  C_inClear AT %IW615 : UINT;
  C_outPhase AT %QW415 : UINT;
  C_outMove AT %QW427 : UINT;
  C_outDose AT %QW428 : UINT;
  C_outDrain AT %QW429 : UINT;
  C_outPermit AT %QW430 : UINT;
  C_outFailure AT %QW431 : UINT;
  C_outDestination AT %QW443 : UINT;
  C_outCupDoses AT %QW444 : UINT;
  C_outBlocked AT %QW445 : UINT;
  C_outAge AT %QW446 : UINT;
  C_outEcho AT %QW447 : UINT;
  W_GA1, W_GB2 : DoseGrant;
  W_LineOpen1, W_LineOpen2 : BOOL;
  W_RDrained1, W_RDrained2 : BOOL;
  W_Req AT %IW600 : UINT;
  W_CfgLines AT %IW601 : UINT;
  W_CfgPurge AT %IW602 : UINT;
  W_CfgSteps1 AT %IW603 : UINT;  (* four 4-bit step codes, first step in the lowest nibble *)
  W_CfgSteps2 AT %IW604 : UINT;
  W_SimTick AT %IL200 : LINT;
  W_CfgStart1 AT %IL201 : LINT;
  W_CfgStart2 AT %IL202 : LINT;
  (* Public instruments, 2^-40 fixed point: per line mix, reactor, buffer, fraction 1, fraction 2, receiver,
     head A and head B totaliser; then the reactor temperatures and the hot and cold skid temperatures. *)
  W_M1Mix AT %IL203 : LINT; W_M1Reactor AT %IL204 : LINT; W_M1Buffer AT %IL205 : LINT; W_M1F1 AT %IL206 : LINT;
  W_M1F2 AT %IL207 : LINT; W_M1Receiver AT %IL208 : LINT; W_M1HeadA AT %IL209 : LINT; W_M1HeadB AT %IL210 : LINT;
  W_M2Mix AT %IL211 : LINT; W_M2Reactor AT %IL212 : LINT; W_M2Buffer AT %IL213 : LINT; W_M2F1 AT %IL214 : LINT;
  W_M2F2 AT %IL215 : LINT; W_M2Receiver AT %IL216 : LINT; W_M2HeadA AT %IL217 : LINT; W_M2HeadB AT %IL218 : LINT;
  W_MT1 AT %IL219 : LINT; W_MT2 AT %IL220 : LINT; W_MHot AT %IL221 : LINT; W_MCold AT %IL222 : LINT;

  W_Ack AT %QW400 : UINT;
  W_SafeLatched AT %QW401 : UINT;
  W_Configured AT %QW402 : UINT;
  W_FaultCode AT %QW403 : UINT;
  W_AllDone AT %QW404 : UINT;
  W_LinesEcho AT %QW405 : UINT;
  W_PurgeEcho AT %QW406 : UINT;
  W_StepsEcho1 AT %QW407 : UINT;
  W_QWaterPump AT %QW408 : UINT; W_QStockPump AT %QW409 : UINT; W_QHotPump AT %QW410 : UINT; W_QColdPump AT %QW411 : UINT;
  W_QHotSource AT %QW412 : UINT; W_QColdSource AT %QW413 : UINT;
  W_StepsEcho2 AT %QW414 : UINT;
  (* Line valves, line 1 at QW16..26 and line 2 at QW32..42: water inlet, stock inlet, recirculate, to reactor,
     hot jacket, cold jacket, to buffer, to waste, to receiver, head A, head B. *)
  W_Q1 AT %QW416 : UINT; W_Q2 AT %QW417 : UINT; W_Q3 AT %QW418 : UINT; W_Q4 AT %QW419 : UINT; W_Q5 AT %QW420 : UINT; W_Q6 AT %QW421 : UINT;
  W_Q7 AT %QW422 : UINT; W_Q8 AT %QW423 : UINT; W_Q9 AT %QW424 : UINT; W_Q10 AT %QW425 : UINT; W_Q11 AT %QW426 : UINT;
  W_R1 AT %QW432 : UINT; W_R2 AT %QW433 : UINT; W_R3 AT %QW434 : UINT; W_R4 AT %QW435 : UINT; W_R5 AT %QW436 : UINT; W_R6 AT %QW437 : UINT;
  W_R7 AT %QW438 : UINT; W_R8 AT %QW439 : UINT; W_R9 AT %QW440 : UINT; W_R10 AT %QW441 : UINT; W_R11 AT %QW442 : UINT;
  (* Line status, line 1 at QW48..71 and line 2 at QW72..95. *)
  W_S1Phase AT %QW448 : UINT; W_S1Step AT %QW449 : UINT; W_S1Released AT %QW450 : UINT; W_S1Accepted AT %QW451 : UINT;
  W_S1Rinse AT %QW452 : UINT; W_S1DOpen AT %QW453 : UINT; W_S1DStalls AT %QW454 : UINT; W_S1Hold AT %QW455 : UINT;
  W_S1NTrans AT %QW456 : UINT; W_S1To1 AT %QW457 : UINT; W_S1St1 AT %QW458 : UINT; W_S1To2 AT %QW459 : UINT; W_S1St2 AT %QW460 : UINT;
  W_S1To3 AT %QW461 : UINT; W_S1St3 AT %QW462 : UINT; W_S1To4 AT %QW463 : UINT; W_S1St4 AT %QW464 : UINT; W_S1Charges AT %QW465 : UINT;
  W_S1AState AT %QW466 : UINT; W_S1BState AT %QW467 : UINT; W_S1ADones AT %QW468 : UINT; W_S1BDones AT %QW469 : UINT;
  W_S1APrimed AT %QW470 : UINT; W_S1BPrimed AT %QW471 : UINT;
  W_S2Phase AT %QW472 : UINT; W_S2Step AT %QW473 : UINT; W_S2Released AT %QW474 : UINT; W_S2Accepted AT %QW475 : UINT;
  W_S2Rinse AT %QW476 : UINT; W_S2DOpen AT %QW477 : UINT; W_S2DStalls AT %QW478 : UINT; W_S2Hold AT %QW479 : UINT;
  W_S2NTrans AT %QW480 : UINT; W_S2To1 AT %QW481 : UINT; W_S2St1 AT %QW482 : UINT; W_S2To2 AT %QW483 : UINT; W_S2St2 AT %QW484 : UINT;
  W_S2To3 AT %QW485 : UINT; W_S2St3 AT %QW486 : UINT; W_S2To4 AT %QW487 : UINT; W_S2St4 AT %QW488 : UINT; W_S2Charges AT %QW489 : UINT;
  W_S2AState AT %QW490 : UINT; W_S2BState AT %QW491 : UINT; W_S2ADones AT %QW492 : UINT; W_S2BDones AT %QW493 : UINT;
  W_S2APrimed AT %QW494 : UINT; W_S2BPrimed AT %QW495 : UINT;
  (* Last completed record per head (1A, 1B, 2A, 2B): kind, rejected, opens. *)
  W_K1A AT %QW496 : UINT; W_J1A AT %QW497 : UINT; W_O1A AT %QW498 : UINT;
  W_K1B AT %QW500 : UINT; W_J1B AT %QW501 : UINT; W_O1B AT %QW502 : UINT;
  W_K2A AT %QW504 : UINT; W_J2A AT %QW505 : UINT; W_O2A AT %QW506 : UINT;
  W_K2B AT %QW508 : UINT; W_J2B AT %QW509 : UINT; W_O2B AT %QW510 : UINT;
  W_ClockEcho AT %QL200 : LINT;
  W_P1Share AT %QL201 : LINT; W_P1D AT %QL202 : LINT; W_P1B AT %QL203 : LINT; W_P1Target AT %QL204 : LINT; W_P1HoldS AT %QL205 : LINT;
  W_P2Share AT %QL206 : LINT; W_P2D AT %QL207 : LINT; W_P2B AT %QL208 : LINT; W_P2Target AT %QL209 : LINT; W_P2HoldS AT %QL210 : LINT;
  W_T1A AT %QL211 : LINT; W_W1A AT %QL212 : LINT; W_T1B AT %QL213 : LINT; W_W1B AT %QL214 : LINT;
  W_T2A AT %QL215 : LINT; W_W2A AT %QL216 : LINT; W_T2B AT %QL217 : LINT; W_W2B AT %QL218 : LINT;

  W_L1, W_L2 : LineRecipe;
  W_A1, W_B1, W_A2, W_B2 : FillLane;
  W_LastTick : LINT := 0;
  W_NLines : INT := 0;
  W_Now : LREAL;
  W_WaterPump, W_StockPump, W_HotPump, W_ColdPump, W_HotSource, W_ColdSource : LREAL := 0.0;
  W_Hold1, W_Hold2, W_Open1, W_Open2, W_Drained1, W_Drained2, W_DoneNow : BOOL;
  W_X : ARRAY[1..20] OF LREAL;
  W_Th, W_Tc : LREAL;
  W_K : INT;
  (* W3b release hold: hold flags and appended output words. *)
  W_RHold1, W_RHold2 : BOOL;
  W_RQOn AT %QW511 : UINT;
  W_RQHold1 AT %QW512 : UINT;
  W_RQHold2 AT %QW513 : UINT;
  W_RQHeld1 AT %QW514 : UINT;
  W_RQHeld2 AT %QW515 : UINT;
  W_RQEp1 AT %QW516 : UINT;
  W_RQEp2 AT %QW517 : UINT;
  W_RQHeel1 AT %QL219 : LINT;
  W_RQHeel2 AT %QL220 : LINT;
  (* W5 planned stop: hold flag, held codes and appended output words. *)
  W_PHold : BOOL;
  W_PHeld1, W_PHeld2 : INT;
  W_PQOn AT %QW518 : UINT;
  W_PQHeld1 AT %QW519 : UINT;
  W_PQHeld2 AT %QW520 : UINT;
  W_PQHold AT %QW521 : UINT;
  Req_1 AT %IW0 : UINT;
  Block_1 AT %IW1 : UINT;
  CFlags_1 AT %IW2 : UINT;
  CTokKind_1 AT %IW3 : UINT;
  CTokState_1 AT %IW4 : UINT;
  CTokItem_1 AT %IW5 : UINT;
  CQTag_1 AT %IW6 : UINT;
  CBodyTag_1 AT %IW7 : UINT;
  CLidTag_1 AT %IW8 : UINT;
  CScrap_1 AT %IW9 : UINT;
  CEntryTag_1 AT %IW10 : UINT;
  CEntryTag_2 AT %IW11 : UINT;
  CPickCand_1 AT %IW12 : UINT;
  CPickCand_2 AT %IW13 : UINT;
  CEFlags_1 AT %IW14 : UINT;
  OAvail_1 AT %IW15 : UINT;
  OPres_1_L AT %IW16 : UINT; OPres_1_H AT %IW17 : UINT;
  OPres_2_L AT %IW18 : UINT; OPres_2_H AT %IW19 : UINT;
  OPres_3_L AT %IW20 : UINT; OPres_3_H AT %IW21 : UINT;
  OPres_4_L AT %IW22 : UINT; OPres_4_H AT %IW23 : UINT;
  OPres_5_L AT %IW24 : UINT; OPres_5_H AT %IW25 : UINT;
  OPres_6_L AT %IW26 : UINT; OPres_6_H AT %IW27 : UINT;
  OPres_7_L AT %IW28 : UINT; OPres_7_H AT %IW29 : UINT;
  OPres_8_L AT %IW30 : UINT; OPres_8_H AT %IW31 : UINT;
  OPres_9_L AT %IW32 : UINT; OPres_9_H AT %IW33 : UINT;
  OPres_10_L AT %IW34 : UINT; OPres_10_H AT %IW35 : UINT;
  OPres_11_L AT %IW36 : UINT; OPres_11_H AT %IW37 : UINT;
  OPres_12_L AT %IW38 : UINT; OPres_12_H AT %IW39 : UINT;
  OPres_13_L AT %IW40 : UINT; OPres_13_H AT %IW41 : UINT;
  OPres_14_L AT %IW42 : UINT; OPres_14_H AT %IW43 : UINT;
  OPres_15_L AT %IW44 : UINT; OPres_15_H AT %IW45 : UINT;
  OPres_16_L AT %IW46 : UINT; OPres_16_H AT %IW47 : UINT;
  OFully_1_L AT %IW48 : UINT; OFully_1_H AT %IW49 : UINT;
  OFully_2_L AT %IW50 : UINT; OFully_2_H AT %IW51 : UINT;
  OFully_3_L AT %IW52 : UINT; OFully_3_H AT %IW53 : UINT;
  OFully_4_L AT %IW54 : UINT; OFully_4_H AT %IW55 : UINT;
  OFully_5_L AT %IW56 : UINT; OFully_5_H AT %IW57 : UINT;
  OFully_6_L AT %IW58 : UINT; OFully_6_H AT %IW59 : UINT;
  OFully_7_L AT %IW60 : UINT; OFully_7_H AT %IW61 : UINT;
  OFully_8_L AT %IW62 : UINT; OFully_8_H AT %IW63 : UINT;
  OFully_9_L AT %IW64 : UINT; OFully_9_H AT %IW65 : UINT;
  OFully_10_L AT %IW66 : UINT; OFully_10_H AT %IW67 : UINT;
  OFully_11_L AT %IW68 : UINT; OFully_11_H AT %IW69 : UINT;
  OFully_12_L AT %IW70 : UINT; OFully_12_H AT %IW71 : UINT;
  OFully_13_L AT %IW72 : UINT; OFully_13_H AT %IW73 : UINT;
  OFully_14_L AT %IW74 : UINT; OFully_14_H AT %IW75 : UINT;
  OFully_15_L AT %IW76 : UINT; OFully_15_H AT %IW77 : UINT;
  OFully_16_L AT %IW78 : UINT; OFully_16_H AT %IW79 : UINT;
  OAppr_1_L AT %IW80 : UINT; OAppr_1_H AT %IW81 : UINT;
  OAppr_2_L AT %IW82 : UINT; OAppr_2_H AT %IW83 : UINT;
  OAppr_3_L AT %IW84 : UINT; OAppr_3_H AT %IW85 : UINT;
  OAppr_4_L AT %IW86 : UINT; OAppr_4_H AT %IW87 : UINT;
  OAppr_5_L AT %IW88 : UINT; OAppr_5_H AT %IW89 : UINT;
  OAppr_6_L AT %IW90 : UINT; OAppr_6_H AT %IW91 : UINT;
  OAppr_7_L AT %IW92 : UINT; OAppr_7_H AT %IW93 : UINT;
  OAppr_8_L AT %IW94 : UINT; OAppr_8_H AT %IW95 : UINT;
  OAppr_9_L AT %IW96 : UINT; OAppr_9_H AT %IW97 : UINT;
  OAppr_10_L AT %IW98 : UINT; OAppr_10_H AT %IW99 : UINT;
  OAppr_11_L AT %IW100 : UINT; OAppr_11_H AT %IW101 : UINT;
  OAppr_12_L AT %IW102 : UINT; OAppr_12_H AT %IW103 : UINT;
  OAppr_13_L AT %IW104 : UINT; OAppr_13_H AT %IW105 : UINT;
  OAppr_14_L AT %IW106 : UINT; OAppr_14_H AT %IW107 : UINT;
  OAppr_15_L AT %IW108 : UINT; OAppr_15_H AT %IW109 : UINT;
  OAppr_16_L AT %IW110 : UINT; OAppr_16_H AT %IW111 : UINT;
  OSeat_1_L AT %IW112 : UINT; OSeat_1_H AT %IW113 : UINT;
  OSeat_2_L AT %IW114 : UINT; OSeat_2_H AT %IW115 : UINT;
  OSeat_3_L AT %IW116 : UINT; OSeat_3_H AT %IW117 : UINT;
  OSeat_4_L AT %IW118 : UINT; OSeat_4_H AT %IW119 : UINT;
  OSeat_5_L AT %IW120 : UINT; OSeat_5_H AT %IW121 : UINT;
  OSeat_6_L AT %IW122 : UINT; OSeat_6_H AT %IW123 : UINT;
  OSeat_7_L AT %IW124 : UINT; OSeat_7_H AT %IW125 : UINT;
  OSeat_8_L AT %IW126 : UINT; OSeat_8_H AT %IW127 : UINT;
  OSeat_9_L AT %IW128 : UINT; OSeat_9_H AT %IW129 : UINT;
  OSeat_10_L AT %IW130 : UINT; OSeat_10_H AT %IW131 : UINT;
  OSeat_11_L AT %IW132 : UINT; OSeat_11_H AT %IW133 : UINT;
  OSeat_12_L AT %IW134 : UINT; OSeat_12_H AT %IW135 : UINT;
  OSeat_13_L AT %IW136 : UINT; OSeat_13_H AT %IW137 : UINT;
  OSeat_14_L AT %IW138 : UINT; OSeat_14_H AT %IW139 : UINT;
  OSeat_15_L AT %IW140 : UINT; OSeat_15_H AT %IW141 : UINT;
  OSeat_16_L AT %IW142 : UINT; OSeat_16_H AT %IW143 : UINT;
  OStop_1_L AT %IW144 : UINT; OStop_1_H AT %IW145 : UINT;
  OStop_2_L AT %IW146 : UINT; OStop_2_H AT %IW147 : UINT;
  OStop_3_L AT %IW148 : UINT; OStop_3_H AT %IW149 : UINT;
  OStop_4_L AT %IW150 : UINT; OStop_4_H AT %IW151 : UINT;
  OStop_5_L AT %IW152 : UINT; OStop_5_H AT %IW153 : UINT;
  OStop_6_L AT %IW154 : UINT; OStop_6_H AT %IW155 : UINT;
  OStop_7_L AT %IW156 : UINT; OStop_7_H AT %IW157 : UINT;
  OStop_8_L AT %IW158 : UINT; OStop_8_H AT %IW159 : UINT;
  OStop_9_L AT %IW160 : UINT; OStop_9_H AT %IW161 : UINT;
  OStop_10_L AT %IW162 : UINT; OStop_10_H AT %IW163 : UINT;
  OStop_11_L AT %IW164 : UINT; OStop_11_H AT %IW165 : UINT;
  OStop_12_L AT %IW166 : UINT; OStop_12_H AT %IW167 : UINT;
  OStop_13_L AT %IW168 : UINT; OStop_13_H AT %IW169 : UINT;
  OStop_14_L AT %IW170 : UINT; OStop_14_H AT %IW171 : UINT;
  OStop_15_L AT %IW172 : UINT; OStop_15_H AT %IW173 : UINT;
  OStop_16_L AT %IW174 : UINT; OStop_16_H AT %IW175 : UINT;
  KBody_1 AT %IW176 : UINT;
  KBody_2 AT %IW177 : UINT;
  KSrcLid_1 AT %IW178 : UINT;
  KSrcLid_2 AT %IW179 : UINT;
  KLid_1 AT %IW180 : UINT;
  KLid_2 AT %IW181 : UINT;
  KBits_1_L AT %IW182 : UINT; KBits_1_H AT %IW183 : UINT;
  KBits_2_L AT %IW184 : UINT; KBits_2_H AT %IW185 : UINT;
  KExit_1 AT %IW186 : UINT;
  KExit_2 AT %IW187 : UINT;
  SAvail_1_L AT %IW188 : UINT; SAvail_1_H AT %IW189 : UINT;
  SPres_1_L AT %IW190 : UINT; SPres_1_H AT %IW191 : UINT;
  SPres_2_L AT %IW192 : UINT; SPres_2_H AT %IW193 : UINT;
  SPres_3_L AT %IW194 : UINT; SPres_3_H AT %IW195 : UINT;
  SPres_4_L AT %IW196 : UINT; SPres_4_H AT %IW197 : UINT;
  SPres_5_L AT %IW198 : UINT; SPres_5_H AT %IW199 : UINT;
  SPres_6_L AT %IW200 : UINT; SPres_6_H AT %IW201 : UINT;
  SPres_7_L AT %IW202 : UINT; SPres_7_H AT %IW203 : UINT;
  SPres_8_L AT %IW204 : UINT; SPres_8_H AT %IW205 : UINT;
  SPres_9_L AT %IW206 : UINT; SPres_9_H AT %IW207 : UINT;
  SPres_10_L AT %IW208 : UINT; SPres_10_H AT %IW209 : UINT;
  SPres_11_L AT %IW210 : UINT; SPres_11_H AT %IW211 : UINT;
  SPres_12_L AT %IW212 : UINT; SPres_12_H AT %IW213 : UINT;
  SPres_13_L AT %IW214 : UINT; SPres_13_H AT %IW215 : UINT;
  SPres_14_L AT %IW216 : UINT; SPres_14_H AT %IW217 : UINT;
  SPres_15_L AT %IW218 : UINT; SPres_15_H AT %IW219 : UINT;
  SPres_16_L AT %IW220 : UINT; SPres_16_H AT %IW221 : UINT;
  SPres_17_L AT %IW222 : UINT; SPres_17_H AT %IW223 : UINT;
  SPres_18_L AT %IW224 : UINT; SPres_18_H AT %IW225 : UINT;
  SPres_19_L AT %IW226 : UINT; SPres_19_H AT %IW227 : UINT;
  SPres_20_L AT %IW228 : UINT; SPres_20_H AT %IW229 : UINT;
  SPres_21_L AT %IW230 : UINT; SPres_21_H AT %IW231 : UINT;
  SPres_22_L AT %IW232 : UINT; SPres_22_H AT %IW233 : UINT;
  SPres_23_L AT %IW234 : UINT; SPres_23_H AT %IW235 : UINT;
  SPres_24_L AT %IW236 : UINT; SPres_24_H AT %IW237 : UINT;
  SPres_25_L AT %IW238 : UINT; SPres_25_H AT %IW239 : UINT;
  SPres_26_L AT %IW240 : UINT; SPres_26_H AT %IW241 : UINT;
  SPres_27_L AT %IW242 : UINT; SPres_27_H AT %IW243 : UINT;
  SPres_28_L AT %IW244 : UINT; SPres_28_H AT %IW245 : UINT;
  SPres_29_L AT %IW246 : UINT; SPres_29_H AT %IW247 : UINT;
  SPres_30_L AT %IW248 : UINT; SPres_30_H AT %IW249 : UINT;
  SPres_31_L AT %IW250 : UINT; SPres_31_H AT %IW251 : UINT;
  SPres_32_L AT %IW252 : UINT; SPres_32_H AT %IW253 : UINT;
  SFully_1_L AT %IW254 : UINT; SFully_1_H AT %IW255 : UINT;
  SFully_2_L AT %IW256 : UINT; SFully_2_H AT %IW257 : UINT;
  SFully_3_L AT %IW258 : UINT; SFully_3_H AT %IW259 : UINT;
  SFully_4_L AT %IW260 : UINT; SFully_4_H AT %IW261 : UINT;
  SFully_5_L AT %IW262 : UINT; SFully_5_H AT %IW263 : UINT;
  SFully_6_L AT %IW264 : UINT; SFully_6_H AT %IW265 : UINT;
  SFully_7_L AT %IW266 : UINT; SFully_7_H AT %IW267 : UINT;
  SFully_8_L AT %IW268 : UINT; SFully_8_H AT %IW269 : UINT;
  SFully_9_L AT %IW270 : UINT; SFully_9_H AT %IW271 : UINT;
  SFully_10_L AT %IW272 : UINT; SFully_10_H AT %IW273 : UINT;
  SFully_11_L AT %IW274 : UINT; SFully_11_H AT %IW275 : UINT;
  SFully_12_L AT %IW276 : UINT; SFully_12_H AT %IW277 : UINT;
  SFully_13_L AT %IW278 : UINT; SFully_13_H AT %IW279 : UINT;
  SFully_14_L AT %IW280 : UINT; SFully_14_H AT %IW281 : UINT;
  SFully_15_L AT %IW282 : UINT; SFully_15_H AT %IW283 : UINT;
  SFully_16_L AT %IW284 : UINT; SFully_16_H AT %IW285 : UINT;
  SFully_17_L AT %IW286 : UINT; SFully_17_H AT %IW287 : UINT;
  SFully_18_L AT %IW288 : UINT; SFully_18_H AT %IW289 : UINT;
  SFully_19_L AT %IW290 : UINT; SFully_19_H AT %IW291 : UINT;
  SFully_20_L AT %IW292 : UINT; SFully_20_H AT %IW293 : UINT;
  SFully_21_L AT %IW294 : UINT; SFully_21_H AT %IW295 : UINT;
  SFully_22_L AT %IW296 : UINT; SFully_22_H AT %IW297 : UINT;
  SFully_23_L AT %IW298 : UINT; SFully_23_H AT %IW299 : UINT;
  SFully_24_L AT %IW300 : UINT; SFully_24_H AT %IW301 : UINT;
  SFully_25_L AT %IW302 : UINT; SFully_25_H AT %IW303 : UINT;
  SFully_26_L AT %IW304 : UINT; SFully_26_H AT %IW305 : UINT;
  SFully_27_L AT %IW306 : UINT; SFully_27_H AT %IW307 : UINT;
  SFully_28_L AT %IW308 : UINT; SFully_28_H AT %IW309 : UINT;
  SFully_29_L AT %IW310 : UINT; SFully_29_H AT %IW311 : UINT;
  SFully_30_L AT %IW312 : UINT; SFully_30_H AT %IW313 : UINT;
  SFully_31_L AT %IW314 : UINT; SFully_31_H AT %IW315 : UINT;
  SFully_32_L AT %IW316 : UINT; SFully_32_H AT %IW317 : UINT;
  SAppr_1_L AT %IW318 : UINT; SAppr_1_H AT %IW319 : UINT;
  SAppr_2_L AT %IW320 : UINT; SAppr_2_H AT %IW321 : UINT;
  SAppr_3_L AT %IW322 : UINT; SAppr_3_H AT %IW323 : UINT;
  SAppr_4_L AT %IW324 : UINT; SAppr_4_H AT %IW325 : UINT;
  SAppr_5_L AT %IW326 : UINT; SAppr_5_H AT %IW327 : UINT;
  SAppr_6_L AT %IW328 : UINT; SAppr_6_H AT %IW329 : UINT;
  SAppr_7_L AT %IW330 : UINT; SAppr_7_H AT %IW331 : UINT;
  SAppr_8_L AT %IW332 : UINT; SAppr_8_H AT %IW333 : UINT;
  SAppr_9_L AT %IW334 : UINT; SAppr_9_H AT %IW335 : UINT;
  SAppr_10_L AT %IW336 : UINT; SAppr_10_H AT %IW337 : UINT;
  SAppr_11_L AT %IW338 : UINT; SAppr_11_H AT %IW339 : UINT;
  SAppr_12_L AT %IW340 : UINT; SAppr_12_H AT %IW341 : UINT;
  SAppr_13_L AT %IW342 : UINT; SAppr_13_H AT %IW343 : UINT;
  SAppr_14_L AT %IW344 : UINT; SAppr_14_H AT %IW345 : UINT;
  SAppr_15_L AT %IW346 : UINT; SAppr_15_H AT %IW347 : UINT;
  SAppr_16_L AT %IW348 : UINT; SAppr_16_H AT %IW349 : UINT;
  SAppr_17_L AT %IW350 : UINT; SAppr_17_H AT %IW351 : UINT;
  SAppr_18_L AT %IW352 : UINT; SAppr_18_H AT %IW353 : UINT;
  SAppr_19_L AT %IW354 : UINT; SAppr_19_H AT %IW355 : UINT;
  SAppr_20_L AT %IW356 : UINT; SAppr_20_H AT %IW357 : UINT;
  SAppr_21_L AT %IW358 : UINT; SAppr_21_H AT %IW359 : UINT;
  SAppr_22_L AT %IW360 : UINT; SAppr_22_H AT %IW361 : UINT;
  SAppr_23_L AT %IW362 : UINT; SAppr_23_H AT %IW363 : UINT;
  SAppr_24_L AT %IW364 : UINT; SAppr_24_H AT %IW365 : UINT;
  SAppr_25_L AT %IW366 : UINT; SAppr_25_H AT %IW367 : UINT;
  SAppr_26_L AT %IW368 : UINT; SAppr_26_H AT %IW369 : UINT;
  SAppr_27_L AT %IW370 : UINT; SAppr_27_H AT %IW371 : UINT;
  SAppr_28_L AT %IW372 : UINT; SAppr_28_H AT %IW373 : UINT;
  SAppr_29_L AT %IW374 : UINT; SAppr_29_H AT %IW375 : UINT;
  SAppr_30_L AT %IW376 : UINT; SAppr_30_H AT %IW377 : UINT;
  SAppr_31_L AT %IW378 : UINT; SAppr_31_H AT %IW379 : UINT;
  SAppr_32_L AT %IW380 : UINT; SAppr_32_H AT %IW381 : UINT;
  SSeat_1_L AT %IW382 : UINT; SSeat_1_H AT %IW383 : UINT;
  SSeat_2_L AT %IW384 : UINT; SSeat_2_H AT %IW385 : UINT;
  SSeat_3_L AT %IW386 : UINT; SSeat_3_H AT %IW387 : UINT;
  SSeat_4_L AT %IW388 : UINT; SSeat_4_H AT %IW389 : UINT;
  SSeat_5_L AT %IW390 : UINT; SSeat_5_H AT %IW391 : UINT;
  SSeat_6_L AT %IW392 : UINT; SSeat_6_H AT %IW393 : UINT;
  SSeat_7_L AT %IW394 : UINT; SSeat_7_H AT %IW395 : UINT;
  SSeat_8_L AT %IW396 : UINT; SSeat_8_H AT %IW397 : UINT;
  SSeat_9_L AT %IW398 : UINT; SSeat_9_H AT %IW399 : UINT;
  SSeat_10_L AT %IW400 : UINT; SSeat_10_H AT %IW401 : UINT;
  SSeat_11_L AT %IW402 : UINT; SSeat_11_H AT %IW403 : UINT;
  SSeat_12_L AT %IW404 : UINT; SSeat_12_H AT %IW405 : UINT;
  SSeat_13_L AT %IW406 : UINT; SSeat_13_H AT %IW407 : UINT;
  SSeat_14_L AT %IW408 : UINT; SSeat_14_H AT %IW409 : UINT;
  SSeat_15_L AT %IW410 : UINT; SSeat_15_H AT %IW411 : UINT;
  SSeat_16_L AT %IW412 : UINT; SSeat_16_H AT %IW413 : UINT;
  SSeat_17_L AT %IW414 : UINT; SSeat_17_H AT %IW415 : UINT;
  SSeat_18_L AT %IW416 : UINT; SSeat_18_H AT %IW417 : UINT;
  SSeat_19_L AT %IW418 : UINT; SSeat_19_H AT %IW419 : UINT;
  SSeat_20_L AT %IW420 : UINT; SSeat_20_H AT %IW421 : UINT;
  SSeat_21_L AT %IW422 : UINT; SSeat_21_H AT %IW423 : UINT;
  SSeat_22_L AT %IW424 : UINT; SSeat_22_H AT %IW425 : UINT;
  SSeat_23_L AT %IW426 : UINT; SSeat_23_H AT %IW427 : UINT;
  SSeat_24_L AT %IW428 : UINT; SSeat_24_H AT %IW429 : UINT;
  SSeat_25_L AT %IW430 : UINT; SSeat_25_H AT %IW431 : UINT;
  SSeat_26_L AT %IW432 : UINT; SSeat_26_H AT %IW433 : UINT;
  SSeat_27_L AT %IW434 : UINT; SSeat_27_H AT %IW435 : UINT;
  SSeat_28_L AT %IW436 : UINT; SSeat_28_H AT %IW437 : UINT;
  SSeat_29_L AT %IW438 : UINT; SSeat_29_H AT %IW439 : UINT;
  SSeat_30_L AT %IW440 : UINT; SSeat_30_H AT %IW441 : UINT;
  SSeat_31_L AT %IW442 : UINT; SSeat_31_H AT %IW443 : UINT;
  SSeat_32_L AT %IW444 : UINT; SSeat_32_H AT %IW445 : UINT;
  SStop_1_L AT %IW446 : UINT; SStop_1_H AT %IW447 : UINT;
  SStop_2_L AT %IW448 : UINT; SStop_2_H AT %IW449 : UINT;
  SStop_3_L AT %IW450 : UINT; SStop_3_H AT %IW451 : UINT;
  SStop_4_L AT %IW452 : UINT; SStop_4_H AT %IW453 : UINT;
  SStop_5_L AT %IW454 : UINT; SStop_5_H AT %IW455 : UINT;
  SStop_6_L AT %IW456 : UINT; SStop_6_H AT %IW457 : UINT;
  SStop_7_L AT %IW458 : UINT; SStop_7_H AT %IW459 : UINT;
  SStop_8_L AT %IW460 : UINT; SStop_8_H AT %IW461 : UINT;
  SStop_9_L AT %IW462 : UINT; SStop_9_H AT %IW463 : UINT;
  SStop_10_L AT %IW464 : UINT; SStop_10_H AT %IW465 : UINT;
  SStop_11_L AT %IW466 : UINT; SStop_11_H AT %IW467 : UINT;
  SStop_12_L AT %IW468 : UINT; SStop_12_H AT %IW469 : UINT;
  SStop_13_L AT %IW470 : UINT; SStop_13_H AT %IW471 : UINT;
  SStop_14_L AT %IW472 : UINT; SStop_14_H AT %IW473 : UINT;
  SStop_15_L AT %IW474 : UINT; SStop_15_H AT %IW475 : UINT;
  SStop_16_L AT %IW476 : UINT; SStop_16_H AT %IW477 : UINT;
  SStop_17_L AT %IW478 : UINT; SStop_17_H AT %IW479 : UINT;
  SStop_18_L AT %IW480 : UINT; SStop_18_H AT %IW481 : UINT;
  SStop_19_L AT %IW482 : UINT; SStop_19_H AT %IW483 : UINT;
  SStop_20_L AT %IW484 : UINT; SStop_20_H AT %IW485 : UINT;
  SStop_21_L AT %IW486 : UINT; SStop_21_H AT %IW487 : UINT;
  SStop_22_L AT %IW488 : UINT; SStop_22_H AT %IW489 : UINT;
  SStop_23_L AT %IW490 : UINT; SStop_23_H AT %IW491 : UINT;
  SStop_24_L AT %IW492 : UINT; SStop_24_H AT %IW493 : UINT;
  SStop_25_L AT %IW494 : UINT; SStop_25_H AT %IW495 : UINT;
  SStop_26_L AT %IW496 : UINT; SStop_26_H AT %IW497 : UINT;
  SStop_27_L AT %IW498 : UINT; SStop_27_H AT %IW499 : UINT;
  SStop_28_L AT %IW500 : UINT; SStop_28_H AT %IW501 : UINT;
  SStop_29_L AT %IW502 : UINT; SStop_29_H AT %IW503 : UINT;
  SStop_30_L AT %IW504 : UINT; SStop_30_H AT %IW505 : UINT;
  SStop_31_L AT %IW506 : UINT; SStop_31_H AT %IW507 : UINT;
  SStop_32_L AT %IW508 : UINT; SStop_32_H AT %IW509 : UINT;
  FItem_1 AT %IW510 : UINT;
  FItem_2 AT %IW511 : UINT;
  FBits_1 AT %IW512 : UINT;
  FBits_2 AT %IW513 : UINT;
  WBody_1 AT %IW514 : UINT;
  WBody_2 AT %IW515 : UINT;
  WBits_1 AT %IW516 : UINT;
  WBits_2 AT %IW517 : UINT;
  PickClear_1 AT %IW518 : UINT;
  ORecSeq_1 AT %IW519 : UINT;
  ORecItem_1 AT %IW520 : UINT;
  ORecOutcome_1 AT %IW521 : UINT;
  OColPause_1 AT %IW522 : UINT;
  IdExit_1 AT %IW523 : UINT;
  OHi_1 AT %IW524 : UINT;
  OHi_2 AT %IW525 : UINT;
  OHi_3 AT %IW526 : UINT;
  OHi_4 AT %IW527 : UINT;
  OHi_5 AT %IW528 : UINT;
  OHi_6 AT %IW529 : UINT;
  OHi_7 AT %IW530 : UINT;
  OHi_8 AT %IW531 : UINT;
  OHi_9 AT %IW532 : UINT;
  OHi_10 AT %IW533 : UINT;
  OHi_11 AT %IW534 : UINT;
  OHi_12 AT %IW535 : UINT;
  OHi_13 AT %IW536 : UINT;
  OHi_14 AT %IW537 : UINT;
  OHi_15 AT %IW538 : UINT;
  OHi_16 AT %IW539 : UINT;
  IdBind_1 AT %IW540 : UINT;
  IdBind_2 AT %IW541 : UINT;
  SHi_1 AT %IW542 : UINT;
  SHi_2 AT %IW543 : UINT;
  SHi_3 AT %IW544 : UINT;
  SHi_4 AT %IW545 : UINT;
  SHi_5 AT %IW546 : UINT;
  SHi_6 AT %IW547 : UINT;
  SHi_7 AT %IW548 : UINT;
  SHi_8 AT %IW549 : UINT;
  SHi_9 AT %IW550 : UINT;
  SHi_10 AT %IW551 : UINT;
  SHi_11 AT %IW552 : UINT;
  SHi_12 AT %IW553 : UINT;
  SHi_13 AT %IW554 : UINT;
  SHi_14 AT %IW555 : UINT;
  SHi_15 AT %IW556 : UINT;
  SHi_16 AT %IW557 : UINT;
  SHi_17 AT %IW558 : UINT;
  SHi_18 AT %IW559 : UINT;
  SHi_19 AT %IW560 : UINT;
  SHi_20 AT %IW561 : UINT;
  SHi_21 AT %IW562 : UINT;
  SHi_22 AT %IW563 : UINT;
  SHi_23 AT %IW564 : UINT;
  SHi_24 AT %IW565 : UINT;
  SHi_25 AT %IW566 : UINT;
  SHi_26 AT %IW567 : UINT;
  SHi_27 AT %IW568 : UINT;
  SHi_28 AT %IW569 : UINT;
  SHi_29 AT %IW570 : UINT;
  SHi_30 AT %IW571 : UINT;
  SHi_31 AT %IW572 : UINT;
  SHi_32 AT %IW573 : UINT;
  PStopSeq_1 AT %IW574 : UINT;
  PStopCmd_1 AT %IW575 : UINT;
  Tick_1 AT %IL0 : LINT;
  CGripLoad_1 AT %IL1 : LINT;
  CQLoad_1 AT %IL2 : LINT;
  CProof_1 AT %IL3 : LINT;
  CProof_2 AT %IL4 : LINT;
  CProof_3 AT %IL5 : LINT;
  CProof_4 AT %IL6 : LINT;
  CProof_5 AT %IL7 : LINT;
  CProof_6 AT %IL8 : LINT;
  CProof_7 AT %IL9 : LINT;
  CProof_8 AT %IL10 : LINT;
  CProof_9 AT %IL11 : LINT;
  CProof_10 AT %IL12 : LINT;
  CProof_11 AT %IL13 : LINT;
  CProof_12 AT %IL14 : LINT;
  CProof_13 AT %IL15 : LINT;
  CProof_14 AT %IL16 : LINT;
  CProof_15 AT %IL17 : LINT;
  CProof_16 AT %IL18 : LINT;
  CProof_17 AT %IL19 : LINT;
  CProof_18 AT %IL20 : LINT;
  CProof_19 AT %IL21 : LINT;
  CProof_20 AT %IL22 : LINT;
  CProof_21 AT %IL23 : LINT;
  CEntryLoad_1 AT %IL24 : LINT;
  CEntryLoad_2 AT %IL25 : LINT;
  OEnc_1 AT %IL26 : LINT;
  OEnc_2 AT %IL27 : LINT;
  OEnc_3 AT %IL28 : LINT;
  OEnc_4 AT %IL29 : LINT;
  OEnc_5 AT %IL30 : LINT;
  OEnc_6 AT %IL31 : LINT;
  OEnc_7 AT %IL32 : LINT;
  OEnc_8 AT %IL33 : LINT;
  OEnc_9 AT %IL34 : LINT;
  OEnc_10 AT %IL35 : LINT;
  OEnc_11 AT %IL36 : LINT;
  OEnc_12 AT %IL37 : LINT;
  OEnc_13 AT %IL38 : LINT;
  OEnc_14 AT %IL39 : LINT;
  OEnc_15 AT %IL40 : LINT;
  OEnc_16 AT %IL41 : LINT;
  OBelt_1 AT %IL42 : LINT;
  OBelt_2 AT %IL43 : LINT;
  OBelt_3 AT %IL44 : LINT;
  OBelt_4 AT %IL45 : LINT;
  OBelt_5 AT %IL46 : LINT;
  OBelt_6 AT %IL47 : LINT;
  OBelt_7 AT %IL48 : LINT;
  OBelt_8 AT %IL49 : LINT;
  OBelt_9 AT %IL50 : LINT;
  OBelt_10 AT %IL51 : LINT;
  OBelt_11 AT %IL52 : LINT;
  OBelt_12 AT %IL53 : LINT;
  OBelt_13 AT %IL54 : LINT;
  OBelt_14 AT %IL55 : LINT;
  OBelt_15 AT %IL56 : LINT;
  OBelt_16 AT %IL57 : LINT;
  KPress_1 AT %IL58 : LINT;
  KPress_2 AT %IL59 : LINT;
  SEnc_1 AT %IL60 : LINT;
  SEnc_2 AT %IL61 : LINT;
  SEnc_3 AT %IL62 : LINT;
  SEnc_4 AT %IL63 : LINT;
  SEnc_5 AT %IL64 : LINT;
  SEnc_6 AT %IL65 : LINT;
  SEnc_7 AT %IL66 : LINT;
  SEnc_8 AT %IL67 : LINT;
  SEnc_9 AT %IL68 : LINT;
  SEnc_10 AT %IL69 : LINT;
  SEnc_11 AT %IL70 : LINT;
  SEnc_12 AT %IL71 : LINT;
  SEnc_13 AT %IL72 : LINT;
  SEnc_14 AT %IL73 : LINT;
  SEnc_15 AT %IL74 : LINT;
  SEnc_16 AT %IL75 : LINT;
  SEnc_17 AT %IL76 : LINT;
  SEnc_18 AT %IL77 : LINT;
  SEnc_19 AT %IL78 : LINT;
  SEnc_20 AT %IL79 : LINT;
  SEnc_21 AT %IL80 : LINT;
  SEnc_22 AT %IL81 : LINT;
  SEnc_23 AT %IL82 : LINT;
  SEnc_24 AT %IL83 : LINT;
  SEnc_25 AT %IL84 : LINT;
  SEnc_26 AT %IL85 : LINT;
  SEnc_27 AT %IL86 : LINT;
  SEnc_28 AT %IL87 : LINT;
  SEnc_29 AT %IL88 : LINT;
  SEnc_30 AT %IL89 : LINT;
  SEnc_31 AT %IL90 : LINT;
  SEnc_32 AT %IL91 : LINT;
  SBelt_1 AT %IL92 : LINT;
  SBelt_2 AT %IL93 : LINT;
  SBelt_3 AT %IL94 : LINT;
  SBelt_4 AT %IL95 : LINT;
  SBelt_5 AT %IL96 : LINT;
  SBelt_6 AT %IL97 : LINT;
  SBelt_7 AT %IL98 : LINT;
  SBelt_8 AT %IL99 : LINT;
  SBelt_9 AT %IL100 : LINT;
  SBelt_10 AT %IL101 : LINT;
  SBelt_11 AT %IL102 : LINT;
  SBelt_12 AT %IL103 : LINT;
  SBelt_13 AT %IL104 : LINT;
  SBelt_14 AT %IL105 : LINT;
  SBelt_15 AT %IL106 : LINT;
  SBelt_16 AT %IL107 : LINT;
  SBelt_17 AT %IL108 : LINT;
  SBelt_18 AT %IL109 : LINT;
  SBelt_19 AT %IL110 : LINT;
  SBelt_20 AT %IL111 : LINT;
  SBelt_21 AT %IL112 : LINT;
  SBelt_22 AT %IL113 : LINT;
  SBelt_23 AT %IL114 : LINT;
  SBelt_24 AT %IL115 : LINT;
  SBelt_25 AT %IL116 : LINT;
  SBelt_26 AT %IL117 : LINT;
  SBelt_27 AT %IL118 : LINT;
  SBelt_28 AT %IL119 : LINT;
  SBelt_29 AT %IL120 : LINT;
  SBelt_30 AT %IL121 : LINT;
  SBelt_31 AT %IL122 : LINT;
  SBelt_32 AT %IL123 : LINT;
  FLoad_1 AT %IL124 : LINT;
  FLoad_2 AT %IL125 : LINT;
  FFlow_1 AT %IL126 : LINT;
  FFlow_2 AT %IL127 : LINT;
  FValve_1 AT %IL128 : LINT;
  FValve_2 AT %IL129 : LINT;
  WGross_1 AT %IL130 : LINT;
  WGross_2 AT %IL131 : LINT;
  Ack_1 AT %QW0 : UINT;
  BlockEcho_1 AT %QW1 : UINT;
  SafeLatched_1 AT %QW2 : UINT;
  ClockFault_1 AT %QW3 : UINT;
  CellQ_1 AT %QW4 : UINT;
  CellQ_2 AT %QW5 : UINT;
  CellQ_3 AT %QW6 : UINT;
  CellQ_4 AT %QW7 : UINT;
  CellQ_5 AT %QW8 : UINT;
  CellQ_6 AT %QW9 : UINT;
  CellQ_7 AT %QW10 : UINT;
  CellQ_8 AT %QW11 : UINT;
  CellQ_9 AT %QW12 : UINT;
  CellQ_10 AT %QW13 : UINT;
  CellQ_11 AT %QW14 : UINT;
  CellQ_12 AT %QW15 : UINT;
  CellQ_13 AT %QW16 : UINT;
  CellQ_14 AT %QW17 : UINT;
  CellQ_15 AT %QW18 : UINT;
  CellQ_16 AT %QW19 : UINT;
  CellQ_17 AT %QW20 : UINT;
  CellQ_18 AT %QW21 : UINT;
  CellQ_19 AT %QW22 : UINT;
  CellQ_20 AT %QW23 : UINT;
  CellQ_21 AT %QW24 : UINT;
  CellQ_22 AT %QW25 : UINT;
  CellQ_23 AT %QW26 : UINT;
  CellQ_24 AT %QW27 : UINT;
  CellQ_25 AT %QW28 : UINT;
  CellQ_26 AT %QW29 : UINT;
  CellQ_27 AT %QW30 : UINT;
  CellQ_28 AT %QW31 : UINT;
  CellQ_29 AT %QW32 : UINT;
  CellQ_30 AT %QW33 : UINT;
  CellQ_31 AT %QW34 : UINT;
  CellQ_32 AT %QW35 : UINT;
  CellQ_33 AT %QW36 : UINT;
  CellQ_34 AT %QW37 : UINT;
  CellQ_35 AT %QW38 : UINT;
  CellQ_36 AT %QW39 : UINT;
  CellQ_37 AT %QW40 : UINT;
  CellQ_38 AT %QW41 : UINT;
  CellQ_39 AT %QW42 : UINT;
  CellQ_40 AT %QW43 : UINT;
  CellQ_41 AT %QW44 : UINT;
  CellQ_42 AT %QW45 : UINT;
  CellQ_43 AT %QW46 : UINT;
  CellQ_44 AT %QW47 : UINT;
  CellQ_45 AT %QW48 : UINT;
  CellQ_46 AT %QW49 : UINT;
  CellQ_47 AT %QW50 : UINT;
  CellQ_48 AT %QW51 : UINT;
  CellQ_49 AT %QW52 : UINT;
  CellQ_50 AT %QW53 : UINT;
  CellQ_51 AT %QW54 : UINT;
  CellQ_52 AT %QW55 : UINT;
  CellQ_53 AT %QW56 : UINT;
  CellQ_54 AT %QW57 : UINT;
  CellQ_55 AT %QW58 : UINT;
  CellQ_56 AT %QW59 : UINT;
  CellQ_57 AT %QW60 : UINT;
  CellQ_58 AT %QW61 : UINT;
  CellQ_59 AT %QW62 : UINT;
  CellQ_60 AT %QW63 : UINT;
  CellQ_61 AT %QW64 : UINT;
  ORState_1 AT %QW65 : UINT;
  ORState_2 AT %QW66 : UINT;
  ORState_3 AT %QW67 : UINT;
  ORState_4 AT %QW68 : UINT;
  ORState_5 AT %QW69 : UINT;
  ORState_6 AT %QW70 : UINT;
  ORState_7 AT %QW71 : UINT;
  ORState_8 AT %QW72 : UINT;
  ORState_9 AT %QW73 : UINT;
  ORState_10 AT %QW74 : UINT;
  ORState_11 AT %QW75 : UINT;
  ORState_12 AT %QW76 : UINT;
  ORState_13 AT %QW77 : UINT;
  ORState_14 AT %QW78 : UINT;
  ORState_15 AT %QW79 : UINT;
  ORState_16 AT %QW80 : UINT;
  ORState_17 AT %QW81 : UINT;
  ORState_18 AT %QW82 : UINT;
  ONPending_1 AT %QW83 : UINT;
  OPdItem_1 AT %QW84 : UINT;
  OPdItem_2 AT %QW85 : UINT;
  OPdItem_3 AT %QW86 : UINT;
  OPdItem_4 AT %QW87 : UINT;
  OPdRoute_1 AT %QW88 : UINT;
  OPdRoute_2 AT %QW89 : UINT;
  OPdRoute_3 AT %QW90 : UINT;
  OPdRoute_4 AT %QW91 : UINT;
  OLoc_1 AT %QW92 : UINT;
  OLoc_2 AT %QW93 : UINT;
  OLoc_3 AT %QW94 : UINT;
  OLoc_4 AT %QW95 : UINT;
  OLoc_5 AT %QW96 : UINT;
  OLoc_6 AT %QW97 : UINT;
  OLoc_7 AT %QW98 : UINT;
  OLoc_8 AT %QW99 : UINT;
  OLoc_9 AT %QW100 : UINT;
  OLoc_10 AT %QW101 : UINT;
  OLoc_11 AT %QW102 : UINT;
  OLoc_12 AT %QW103 : UINT;
  OLoc_13 AT %QW104 : UINT;
  OLoc_14 AT %QW105 : UINT;
  OLoc_15 AT %QW106 : UINT;
  OLoc_16 AT %QW107 : UINT;
  OLoc_17 AT %QW108 : UINT;
  OLoc_18 AT %QW109 : UINT;
  OPItem_1 AT %QW110 : UINT;
  OPItem_2 AT %QW111 : UINT;
  OPItem_3 AT %QW112 : UINT;
  OPItem_4 AT %QW113 : UINT;
  OPItem_5 AT %QW114 : UINT;
  OPItem_6 AT %QW115 : UINT;
  OPItem_7 AT %QW116 : UINT;
  OPItem_8 AT %QW117 : UINT;
  OPItem_9 AT %QW118 : UINT;
  OPItem_10 AT %QW119 : UINT;
  OPItem_11 AT %QW120 : UINT;
  OPItem_12 AT %QW121 : UINT;
  OPItem_13 AT %QW122 : UINT;
  OPItem_14 AT %QW123 : UINT;
  OPItem_15 AT %QW124 : UINT;
  OPItem_16 AT %QW125 : UINT;
  OPBits_1 AT %QW126 : UINT;
  OPBits_2 AT %QW127 : UINT;
  OPBits_3 AT %QW128 : UINT;
  OPBits_4 AT %QW129 : UINT;
  OPBits_5 AT %QW130 : UINT;
  OPBits_6 AT %QW131 : UINT;
  OPBits_7 AT %QW132 : UINT;
  OPBits_8 AT %QW133 : UINT;
  OPBits_9 AT %QW134 : UINT;
  OPBits_10 AT %QW135 : UINT;
  OPBits_11 AT %QW136 : UINT;
  OPBits_12 AT %QW137 : UINT;
  OPBits_13 AT %QW138 : UINT;
  OPBits_14 AT %QW139 : UINT;
  OPBits_15 AT %QW140 : UINT;
  OPBits_16 AT %QW141 : UINT;
  ONActive_1 AT %QW142 : UINT;
  OAItem_1 AT %QW143 : UINT;
  OAItem_2 AT %QW144 : UINT;
  OAItem_3 AT %QW145 : UINT;
  OAItem_4 AT %QW146 : UINT;
  OASender_1 AT %QW147 : UINT;
  OASender_2 AT %QW148 : UINT;
  OASender_3 AT %QW149 : UINT;
  OASender_4 AT %QW150 : UINT;
  OAReceiver_1 AT %QW151 : UINT;
  OAReceiver_2 AT %QW152 : UINT;
  OAReceiver_3 AT %QW153 : UINT;
  OAReceiver_4 AT %QW154 : UINT;
  OTransfers_1 AT %QW155 : UINT;
  OLastSeq_1 AT %QW156 : UINT;
  KState_1 AT %QW157 : UINT;
  KState_2 AT %QW158 : UINT;
  KCBody_1 AT %QW159 : UINT;
  KCBody_2 AT %QW160 : UINT;
  KCLid_1 AT %QW161 : UINT;
  KCLid_2 AT %QW162 : UINT;
  KCmd_1 AT %QW163 : UINT;
  KCmd_2 AT %QW164 : UINT;
  KPusher_1 AT %QW165 : UINT;
  KPusher_2 AT %QW166 : UINT;
  KNClaims_1 AT %QW167 : UINT;
  KNClaims_2 AT %QW168 : UINT;
  FState_1 AT %QW169 : UINT;
  FState_2 AT %QW170 : UINT;
  FCItem_1 AT %QW171 : UINT;
  FCItem_2 AT %QW172 : UINT;
  FCmd_1 AT %QW173 : UINT;
  FCmd_2 AT %QW174 : UINT;
  FNDone_1 AT %QW175 : UINT;
  FNDone_2 AT %QW176 : UINT;
  WItem_1 AT %QW177 : UINT;
  WItem_2 AT %QW178 : UINT;
  WNSamples_1 AT %QW179 : UINT;
  WNSamples_2 AT %QW180 : UINT;
  WPermit_1 AT %QW181 : UINT;
  WPermit_2 AT %QW182 : UINT;
  WNClaims_1 AT %QW183 : UINT;
  WNClaims_2 AT %QW184 : UINT;
  SLoc_1 AT %QW185 : UINT;
  SLoc_2 AT %QW186 : UINT;
  SLoc_3 AT %QW187 : UINT;
  SLoc_4 AT %QW188 : UINT;
  SLoc_5 AT %QW189 : UINT;
  SLoc_6 AT %QW190 : UINT;
  SLoc_7 AT %QW191 : UINT;
  SLoc_8 AT %QW192 : UINT;
  SLoc_9 AT %QW193 : UINT;
  SLoc_10 AT %QW194 : UINT;
  SLoc_11 AT %QW195 : UINT;
  SLoc_12 AT %QW196 : UINT;
  SLoc_13 AT %QW197 : UINT;
  SLoc_14 AT %QW198 : UINT;
  SLoc_15 AT %QW199 : UINT;
  SLoc_16 AT %QW200 : UINT;
  SLoc_17 AT %QW201 : UINT;
  SLoc_18 AT %QW202 : UINT;
  SPItem_1 AT %QW203 : UINT;
  SPItem_2 AT %QW204 : UINT;
  SPItem_3 AT %QW205 : UINT;
  SPItem_4 AT %QW206 : UINT;
  SPItem_5 AT %QW207 : UINT;
  SPItem_6 AT %QW208 : UINT;
  SPItem_7 AT %QW209 : UINT;
  SPItem_8 AT %QW210 : UINT;
  SPItem_9 AT %QW211 : UINT;
  SPItem_10 AT %QW212 : UINT;
  SPItem_11 AT %QW213 : UINT;
  SPItem_12 AT %QW214 : UINT;
  SPItem_13 AT %QW215 : UINT;
  SPItem_14 AT %QW216 : UINT;
  SPItem_15 AT %QW217 : UINT;
  SPItem_16 AT %QW218 : UINT;
  SPItem_17 AT %QW219 : UINT;
  SPItem_18 AT %QW220 : UINT;
  SPItem_19 AT %QW221 : UINT;
  SPItem_20 AT %QW222 : UINT;
  SPItem_21 AT %QW223 : UINT;
  SPItem_22 AT %QW224 : UINT;
  SPItem_23 AT %QW225 : UINT;
  SPItem_24 AT %QW226 : UINT;
  SPItem_25 AT %QW227 : UINT;
  SPItem_26 AT %QW228 : UINT;
  SPItem_27 AT %QW229 : UINT;
  SPItem_28 AT %QW230 : UINT;
  SPItem_29 AT %QW231 : UINT;
  SPItem_30 AT %QW232 : UINT;
  SPItem_31 AT %QW233 : UINT;
  SPItem_32 AT %QW234 : UINT;
  SPBits_1 AT %QW235 : UINT;
  SPBits_2 AT %QW236 : UINT;
  SPBits_3 AT %QW237 : UINT;
  SPBits_4 AT %QW238 : UINT;
  SPBits_5 AT %QW239 : UINT;
  SPBits_6 AT %QW240 : UINT;
  SPBits_7 AT %QW241 : UINT;
  SPBits_8 AT %QW242 : UINT;
  SPBits_9 AT %QW243 : UINT;
  SPBits_10 AT %QW244 : UINT;
  SPBits_11 AT %QW245 : UINT;
  SPBits_12 AT %QW246 : UINT;
  SPBits_13 AT %QW247 : UINT;
  SPBits_14 AT %QW248 : UINT;
  SPBits_15 AT %QW249 : UINT;
  SPBits_16 AT %QW250 : UINT;
  SPBits_17 AT %QW251 : UINT;
  SPBits_18 AT %QW252 : UINT;
  SPBits_19 AT %QW253 : UINT;
  SPBits_20 AT %QW254 : UINT;
  SPBits_21 AT %QW255 : UINT;
  SPBits_22 AT %QW256 : UINT;
  SPBits_23 AT %QW257 : UINT;
  SPBits_24 AT %QW258 : UINT;
  SPBits_25 AT %QW259 : UINT;
  SPBits_26 AT %QW260 : UINT;
  SPBits_27 AT %QW261 : UINT;
  SPBits_28 AT %QW262 : UINT;
  SPBits_29 AT %QW263 : UINT;
  SPBits_30 AT %QW264 : UINT;
  SPBits_31 AT %QW265 : UINT;
  SPBits_32 AT %QW266 : UINT;
  SNActive_1 AT %QW267 : UINT;
  SAItem_1 AT %QW268 : UINT;
  SAItem_2 AT %QW269 : UINT;
  SAItem_3 AT %QW270 : UINT;
  SAItem_4 AT %QW271 : UINT;
  SAItem_5 AT %QW272 : UINT;
  SAItem_6 AT %QW273 : UINT;
  SAItem_7 AT %QW274 : UINT;
  SAItem_8 AT %QW275 : UINT;
  SASender_1 AT %QW276 : UINT;
  SASender_2 AT %QW277 : UINT;
  SASender_3 AT %QW278 : UINT;
  SASender_4 AT %QW279 : UINT;
  SASender_5 AT %QW280 : UINT;
  SASender_6 AT %QW281 : UINT;
  SASender_7 AT %QW282 : UINT;
  SASender_8 AT %QW283 : UINT;
  SAReceiver_1 AT %QW284 : UINT;
  SAReceiver_2 AT %QW285 : UINT;
  SAReceiver_3 AT %QW286 : UINT;
  SAReceiver_4 AT %QW287 : UINT;
  SAReceiver_5 AT %QW288 : UINT;
  SAReceiver_6 AT %QW289 : UINT;
  SAReceiver_7 AT %QW290 : UINT;
  SAReceiver_8 AT %QW291 : UINT;
  STransfers_1 AT %QW292 : UINT;
  SNExt_1 AT %QW293 : UINT;
  SXState_1 AT %QW294 : UINT;
  SXState_2 AT %QW295 : UINT;
  SXState_3 AT %QW296 : UINT;
  SXState_4 AT %QW297 : UINT;
  SXLastSeq_1 AT %QW298 : UINT;
  Overflow_1 AT %QW299 : UINT;
  ORecReq_1 AT %QW300 : UINT;
  ORecReq_2 AT %QW301 : UINT;
  ORecAck_1 AT %QW302 : UINT;
  ORecReason_1 AT %QW303 : UINT;
  OColReq_1 AT %QW304 : UINT;
  OColReq_2 AT %QW305 : UINT;
  OColRest_1 AT %QW306 : UINT;
  OColRest_2 AT %QW307 : UINT;
  OShipped_1 AT %QW308 : UINT;
  OColPaused_1 AT %QW309 : UINT;
  ODockRefusals_1 AT %QW310 : UINT;
  OUDockHold_1 AT %QW311 : UINT;
  OQ502Outside_1 AT %QW312 : UINT;
  IdFault_1 AT %QW313 : UINT;
  IdFaultCode_1 AT %QW314 : UINT;
  IdBinds_1 AT %QW315 : UINT;
  IdFrees_1 AT %QW316 : UINT;
  IdBindSlot_1 AT %QW317 : UINT;
  IdBindSlot_2 AT %QW318 : UINT;
  IdOverflow_1 AT %QW319 : UINT;
  IdSlotHi_1 AT %QW320 : UINT;
  IdSlotHi_2 AT %QW321 : UINT;
  IdSlotHi_3 AT %QW322 : UINT;
  IdSlotHi_4 AT %QW323 : UINT;
  IdSlotHi_5 AT %QW324 : UINT;
  IdSlotHi_6 AT %QW325 : UINT;
  IdSlotHi_7 AT %QW326 : UINT;
  IdSlotHi_8 AT %QW327 : UINT;
  IdSlotHi_9 AT %QW328 : UINT;
  IdSlotHi_10 AT %QW329 : UINT;
  IdSlotHi_11 AT %QW330 : UINT;
  IdSlotHi_12 AT %QW331 : UINT;
  IdSlotHi_13 AT %QW332 : UINT;
  IdSlotHi_14 AT %QW333 : UINT;
  IdSlotHi_15 AT %QW334 : UINT;
  IdSlotHi_16 AT %QW335 : UINT;
  IdSlotHi_17 AT %QW336 : UINT;
  IdSlotHi_18 AT %QW337 : UINT;
  IdSlotHi_19 AT %QW338 : UINT;
  IdSlotHi_20 AT %QW339 : UINT;
  IdSlotHi_21 AT %QW340 : UINT;
  IdSlotHi_22 AT %QW341 : UINT;
  IdSlotHi_23 AT %QW342 : UINT;
  IdSlotHi_24 AT %QW343 : UINT;
  IdSlotHi_25 AT %QW344 : UINT;
  IdSlotHi_26 AT %QW345 : UINT;
  IdSlotHi_27 AT %QW346 : UINT;
  IdSlotHi_28 AT %QW347 : UINT;
  IdSlotHi_29 AT %QW348 : UINT;
  IdSlotHi_30 AT %QW349 : UINT;
  IdSlotHi_31 AT %QW350 : UINT;
  IdSlotHi_32 AT %QW351 : UINT;
  IdSlotHi_33 AT %QW352 : UINT;
  IdSlotHi_34 AT %QW353 : UINT;
  IdSlotHi_35 AT %QW354 : UINT;
  IdSlotHi_36 AT %QW355 : UINT;
  IdSlotHi_37 AT %QW356 : UINT;
  IdSlotHi_38 AT %QW357 : UINT;
  IdSlotHi_39 AT %QW358 : UINT;
  IdSlotHi_40 AT %QW359 : UINT;
  IdSlotHi_41 AT %QW360 : UINT;
  IdSlotHi_42 AT %QW361 : UINT;
  IdSlotHi_43 AT %QW362 : UINT;
  IdSlotHi_44 AT %QW363 : UINT;
  IdSlotHi_45 AT %QW364 : UINT;
  IdSlotHi_46 AT %QW365 : UINT;
  PStopState_1 AT %QW366 : UINT;
  PStopAck_1 AT %QW367 : UINT;
  PStopRefused_1 AT %QW368 : UINT;
  PStopInFlight_1 AT %QW369 : UINT;
  PStopHeldOrders_1 AT %QW370 : UINT;
  PStopWet_1 AT %QW371 : UINT;
  TickEcho_1 AT %QL0 : LINT;
  CellL_1 AT %QL1 : LINT;
  CellL_2 AT %QL2 : LINT;
  CellL_3 AT %QL3 : LINT;
  CellL_4 AT %QL4 : LINT;
  CellL_5 AT %QL5 : LINT;
  CellL_6 AT %QL6 : LINT;
  CellL_7 AT %QL7 : LINT;
  CellL_8 AT %QL8 : LINT;
  CellL_9 AT %QL9 : LINT;
  CellL_10 AT %QL10 : LINT;
  CellL_11 AT %QL11 : LINT;
  CellL_12 AT %QL12 : LINT;
  CellL_13 AT %QL13 : LINT;
  CellL_14 AT %QL14 : LINT;
  CellL_15 AT %QL15 : LINT;
  CellL_16 AT %QL16 : LINT;
  CellL_17 AT %QL17 : LINT;
  CellL_18 AT %QL18 : LINT;
  CellL_19 AT %QL19 : LINT;
  CellL_20 AT %QL20 : LINT;
  CellL_21 AT %QL21 : LINT;
  CellL_22 AT %QL22 : LINT;
  CellL_23 AT %QL23 : LINT;
  OCmd_1 AT %QL24 : LINT;
  OCmd_2 AT %QL25 : LINT;
  OCmd_3 AT %QL26 : LINT;
  OCmd_4 AT %QL27 : LINT;
  OCmd_5 AT %QL28 : LINT;
  OCmd_6 AT %QL29 : LINT;
  OCmd_7 AT %QL30 : LINT;
  OCmd_8 AT %QL31 : LINT;
  OCmd_9 AT %QL32 : LINT;
  OCmd_10 AT %QL33 : LINT;
  OCmd_11 AT %QL34 : LINT;
  OCmd_12 AT %QL35 : LINT;
  OCmd_13 AT %QL36 : LINT;
  OCmd_14 AT %QL37 : LINT;
  OCmd_15 AT %QL38 : LINT;
  OCmd_16 AT %QL39 : LINT;
  OPdStable_1 AT %QL40 : LINT;
  OPdStable_2 AT %QL41 : LINT;
  OPdStable_3 AT %QL42 : LINT;
  OPdStable_4 AT %QL43 : LINT;
  OPdRecv_1 AT %QL44 : LINT;
  OPdRecv_2 AT %QL45 : LINT;
  OPdRecv_3 AT %QL46 : LINT;
  OPdRecv_4 AT %QL47 : LINT;
  KSince_1 AT %QL48 : LINT;
  KSince_2 AT %QL49 : LINT;
  KStateSince_1 AT %QL50 : LINT;
  KStateSince_2 AT %QL51 : LINT;
  KClaimTick_1 AT %QL52 : LINT;
  KClaimTick_2 AT %QL53 : LINT;
  FFiltered_1 AT %QL54 : LINT;
  FFiltered_2 AT %QL55 : LINT;
  FSince_1 AT %QL56 : LINT;
  FSince_2 AT %QL57 : LINT;
  FSettle_1 AT %QL58 : LINT;
  FSettle_2 AT %QL59 : LINT;
  FDoneLoad_1 AT %QL60 : LINT;
  FDoneLoad_2 AT %QL61 : LINT;
  WSince_1 AT %QL62 : LINT;
  WSince_2 AT %QL63 : LINT;
  WClaimGross_1 AT %QL64 : LINT;
  WClaimGross_2 AT %QL65 : LINT;
  SCmd_1 AT %QL66 : LINT;
  SCmd_2 AT %QL67 : LINT;
  SCmd_3 AT %QL68 : LINT;
  SCmd_4 AT %QL69 : LINT;
  SCmd_5 AT %QL70 : LINT;
  SCmd_6 AT %QL71 : LINT;
  SCmd_7 AT %QL72 : LINT;
  SCmd_8 AT %QL73 : LINT;
  SCmd_9 AT %QL74 : LINT;
  SCmd_10 AT %QL75 : LINT;
  SCmd_11 AT %QL76 : LINT;
  SCmd_12 AT %QL77 : LINT;
  SCmd_13 AT %QL78 : LINT;
  SCmd_14 AT %QL79 : LINT;
  SCmd_15 AT %QL80 : LINT;
  SCmd_16 AT %QL81 : LINT;
  SCmd_17 AT %QL82 : LINT;
  SCmd_18 AT %QL83 : LINT;
  SCmd_19 AT %QL84 : LINT;
  SCmd_20 AT %QL85 : LINT;
  SCmd_21 AT %QL86 : LINT;
  SCmd_22 AT %QL87 : LINT;
  SCmd_23 AT %QL88 : LINT;
  SCmd_24 AT %QL89 : LINT;
  SCmd_25 AT %QL90 : LINT;
  SCmd_26 AT %QL91 : LINT;
  SCmd_27 AT %QL92 : LINT;
  SCmd_28 AT %QL93 : LINT;
  SCmd_29 AT %QL94 : LINT;
  SCmd_30 AT %QL95 : LINT;
  SCmd_31 AT %QL96 : LINT;
  SCmd_32 AT %QL97 : LINT;
  SPRem_1 AT %QL98 : LINT;
  SPRem_2 AT %QL99 : LINT;
  SPRem_3 AT %QL100 : LINT;
  SPRem_4 AT %QL101 : LINT;
  SPRem_5 AT %QL102 : LINT;
  SPRem_6 AT %QL103 : LINT;
  SPRem_7 AT %QL104 : LINT;
  SPRem_8 AT %QL105 : LINT;
  SPRem_9 AT %QL106 : LINT;
  SPRem_10 AT %QL107 : LINT;
  SPRem_11 AT %QL108 : LINT;
  SPRem_12 AT %QL109 : LINT;
  SPRem_13 AT %QL110 : LINT;
  SPRem_14 AT %QL111 : LINT;
  SPRem_15 AT %QL112 : LINT;
  SPRem_16 AT %QL113 : LINT;
  SPRem_17 AT %QL114 : LINT;
  SPRem_18 AT %QL115 : LINT;
  SPRem_19 AT %QL116 : LINT;
  SPRem_20 AT %QL117 : LINT;
  SPRem_21 AT %QL118 : LINT;
  SPRem_22 AT %QL119 : LINT;
  SPRem_23 AT %QL120 : LINT;
  SPRem_24 AT %QL121 : LINT;
  SPRem_25 AT %QL122 : LINT;
  SPRem_26 AT %QL123 : LINT;
  SPRem_27 AT %QL124 : LINT;
  SPRem_28 AT %QL125 : LINT;
  SPRem_29 AT %QL126 : LINT;
  SPRem_30 AT %QL127 : LINT;
  SPRem_31 AT %QL128 : LINT;
  SPRem_32 AT %QL129 : LINT;
  SPParkTick_1 AT %QL130 : LINT;
  SPParkTick_2 AT %QL131 : LINT;
  SPParkTick_3 AT %QL132 : LINT;
  SPParkTick_4 AT %QL133 : LINT;
  SPParkTick_5 AT %QL134 : LINT;
  SPParkTick_6 AT %QL135 : LINT;
  SPParkTick_7 AT %QL136 : LINT;
  SPParkTick_8 AT %QL137 : LINT;
  SPParkTick_9 AT %QL138 : LINT;
  SPParkTick_10 AT %QL139 : LINT;
  SPParkTick_11 AT %QL140 : LINT;
  SPParkTick_12 AT %QL141 : LINT;
  SPParkTick_13 AT %QL142 : LINT;
  SPParkTick_14 AT %QL143 : LINT;
  SPParkTick_15 AT %QL144 : LINT;
  SPParkTick_16 AT %QL145 : LINT;
  SPParkTick_17 AT %QL146 : LINT;
  SPParkTick_18 AT %QL147 : LINT;
  SPParkTick_19 AT %QL148 : LINT;
  SPParkTick_20 AT %QL149 : LINT;
  SPParkTick_21 AT %QL150 : LINT;
  SPParkTick_22 AT %QL151 : LINT;
  SPParkTick_23 AT %QL152 : LINT;
  SPParkTick_24 AT %QL153 : LINT;
  SPParkTick_25 AT %QL154 : LINT;
  SPParkTick_26 AT %QL155 : LINT;
  SPParkTick_27 AT %QL156 : LINT;
  SPParkTick_28 AT %QL157 : LINT;
  SPParkTick_29 AT %QL158 : LINT;
  SPParkTick_30 AT %QL159 : LINT;
  SPParkTick_31 AT %QL160 : LINT;
  SPParkTick_32 AT %QL161 : LINT;
  Req : UINT;
  Flags : UINT;
  ITokKind : UINT; ITokState : UINT; ITokItem : UINT;
  IQTag : UINT; IBodyTag : UINT; ILidTag : UINT; IScrap : UINT;
  IEntryTagG : UINT; IEntryTagR : UINT; INReady : UINT;
  IReady1 : UINT; IReady2 : UINT; IReady3 : UINT; IReady4 : UINT;
  IClaimed1 : UINT; IClaimed2 : UINT; IClaimed3 : UINT; IClaimed4 : UINT;
  IOutSeq : UINT; IOutAccepted : UINT; IOutReason : UINT; IOutEpoch : UINT;
  IInSeq : UINT; IInAccepted : UINT; IInReason : UINT;
  INOut : UINT; INIn : UINT;
  SimTick : LINT;
  IGross1 : LINT; IGross2 : LINT; IGross3 : LINT; IGross4 : LINT;
  IGripLoad : LINT; IQLoad : LINT;
  IBodyX : LINT; IBodyY : LINT; IBodyZ : LINT; IBodySpeed : LINT; IDeck : LINT;
  ILidRel : LINT; ILidGap : LINT; IC1 : LINT; IC2 : LINT;
  IS1 : LINT; IS2 : LINT; IGantry : LINT; ICoarse : LINT; IFine : LINT;
  IFineVel : LINT; IH1 : LINT; IH2 : LINT; IPull : LINT;
  ILX : LINT; ILY : LINT; ILZ : LINT; IELoadG : LINT; IELoadR : LINT;

  Ack : UINT; SafeLatched : UINT; ClockFault : UINT; QMode : UINT;
  QCmdState : UINT; QCmdItem : UINT; QCmdLane : UINT; QCmdRoute : UINT;
  QCmdMotion : UINT; QTokKind : UINT; QTokState : UINT; QTokItem : UINT;
  QGrip : UINT; QFaultCode : UINT; QFaultState : UINT; QFaultReason : UINT;
  QProofBits : UINT; QFine : UINT; QProofState : UINT;
  QInSeq : UINT; QInOp : UINT; QInItem : UINT; QInLane : UINT; QInJob : UINT;
  QOutSeq : UINT; QOutOp : UINT; QOutItem : UINT; QOutRoute : UINT;
  QLoadState : UINT; QLoadItem : UINT; QLoadLane : UINT; QJobs : UINT;
  QLoadSeq : UINT; QQActive : UINT; QTarget : UINT; QNextLane : UINT;
  QResetNeeded : UINT; QNCompleted : UINT;
  QCompleted1 : UINT; QCompleted2 : UINT; QCompleted3 : UINT; QCompleted4 : UINT;
  QNextSequence : UINT; QUnloadState : UINT; QUnloadItem : UINT; QUnloadRoute : UINT;
  QUnloadSeq : UINT; QAwaitSeq : UINT; QAwaitOp : UINT; QUnloadOwner : UINT;
  QProofItem : UINT; QProofLid : UINT; QVerdict : UINT; QProofReason : UINT;
  QHoldSamples : UINT; QScrapReserved : UINT; QScrapBefore : UINT; QProofResets : UINT;
  QCellFaultCode : UINT; QCellFaultState : UINT; QCellFaultReason : UINT;
  QLoadFaultCode : UINT;
  ClockEcho : LINT; QGantryTarget : LINT; QPullTarget : LINT; QOutGross : LINT;
  QLoadMass : LINT; QProofGross : LINT; QForceMin : LINT; QForceMax : LINT;
  QMaxRel : LINT; QQualifiedSince : LINT; QProofSince : LINT; QLoadStateSince : LINT;
  QUnloadStateSince : LINT; QProofStateSince : LINT; QLoadSince : LINT;
  QUnloadStableSince : LINT; QProofStableSince : LINT; QScrapSince : LINT;
  QBaseLid : LINT; QBaseX : LINT; QBaseY : LINT; QBaseZ : LINT;
  QLoadFaultState : LINT; QLoadFaultReason : LINT;

  L : Loading;
  U : Unload;
  P : Proof;
  Started : BOOL := FALSE;
  LastTick : LINT := 0;
  Latched : BOOL := FALSE;
  Mode : INT := 1;  (* 1 LOAD, 2 UNLOAD, 3 COMPLETE *)
  UnloadExists : BOOL := FALSE;
  NextLane : INT := 1;
  ResetNeeded : BOOL := FALSE;
  NCompleted : INT := 0;
  Completed : ARRAY[1..4] OF INT;
  NextSequence : INT := 0;
  ProofResets : INT := 0;
  CellFault, CellFaultState, CellFaultReason : INT := 0;
  FirstReady : ARRAY[0..1999] OF LINT;
  FirstReadySet : ARRAY[0..1999] OF BOOL;
  (* scan image *)
  Tick : LINT;
  F : WORD;
  Ready : ARRAY[1..4] OF INT;
  Gross : ARRAY[1..4] OF LREAL;
  Claimed : ARRAY[1..4] OF INT;
  NReady, K, J, Best, Idx, Preferred, Candidates, Route, Claim : INT;
  GripLoad, QLoad, BodyX, BodyY, BodyZ, BodySpeed, Deck, LidRel, LidGap, C1, C2, S1, S2 : LREAL;
  Gantry, Coarse, Fine, FineVel, H1, H2, Pull, LX, LY, LZ, ELoadG, ELoadR, HMax, SMax : LREAL;
  Parked, Hold, InCompleted, Use : BOOL;
  ProofReq : INT;
  (* command of this scan *)
  CState, CItem, CLane, CRoute, CMotion, CTokKind, CTokState, CTokItem, CGrip, CFCode, CFState, CFReason : INT;
  InSeq, InOp, InItem, InLane, InJob, OutSeq, OutOp, OutItem, OutRoute : INT;
  OutGross : LREAL;
  VReq : ARRAY[1..1] OF INT;
  VBlock : ARRAY[1..1] OF INT;
  VCFlags : ARRAY[1..1] OF INT;
  VCTokKind : ARRAY[1..1] OF INT;
  VCTokState : ARRAY[1..1] OF INT;
  VCTokItem : ARRAY[1..1] OF INT;
  VCQTag : ARRAY[1..1] OF INT;
  VCBodyTag : ARRAY[1..1] OF INT;
  VCLidTag : ARRAY[1..1] OF INT;
  VCScrap : ARRAY[1..1] OF INT;
  VCEntryTag : ARRAY[1..2] OF INT;
  VCPickCand : ARRAY[1..2] OF INT;
  VCEFlags : ARRAY[1..1] OF INT;
  VOAvail : ARRAY[1..1] OF INT;
  VOPres : ARRAY[1..16] OF DWORD;
  VOFully : ARRAY[1..16] OF DWORD;
  VOAppr : ARRAY[1..16] OF DWORD;
  VOSeat : ARRAY[1..16] OF DWORD;
  VOStop : ARRAY[1..16] OF DWORD;
  VKBody : ARRAY[1..2] OF INT;
  VKSrcLid : ARRAY[1..2] OF INT;
  VKLid : ARRAY[1..2] OF INT;
  VKBits : ARRAY[1..2] OF DWORD;
  VKExit : ARRAY[1..2] OF INT;
  VSAvail : ARRAY[1..1] OF DWORD;
  VSPres : ARRAY[1..32] OF DWORD;
  VSFully : ARRAY[1..32] OF DWORD;
  VSAppr : ARRAY[1..32] OF DWORD;
  VSSeat : ARRAY[1..32] OF DWORD;
  VSStop : ARRAY[1..32] OF DWORD;
  VFItem : ARRAY[1..2] OF INT;
  VFBits : ARRAY[1..2] OF INT;
  VWBody : ARRAY[1..2] OF INT;
  VWBits : ARRAY[1..2] OF INT;
  VPickClear : ARRAY[1..1] OF INT;
  VORecSeq : ARRAY[1..1] OF INT;
  VORecItem : ARRAY[1..1] OF INT;
  VORecOutcome : ARRAY[1..1] OF INT;
  VOColPause : ARRAY[1..1] OF INT;
  VIdExit : ARRAY[1..1] OF INT;
  VOHi : ARRAY[1..16] OF INT;
  VIdBind : ARRAY[1..2] OF INT;
  VSHi : ARRAY[1..32] OF INT;
  VPStopSeq : ARRAY[1..1] OF INT;
  VPStopCmd : ARRAY[1..1] OF INT;
  VTick : ARRAY[1..1] OF LINT;
  VCGripLoad : ARRAY[1..1] OF LINT;
  VCQLoad : ARRAY[1..1] OF LINT;
  VCProof : ARRAY[1..21] OF LINT;
  VCEntryLoad : ARRAY[1..2] OF LINT;
  VOEnc : ARRAY[1..16] OF LINT;
  VOBelt : ARRAY[1..16] OF LINT;
  VKPress : ARRAY[1..2] OF LINT;
  VSEnc : ARRAY[1..32] OF LINT;
  VSBelt : ARRAY[1..32] OF LINT;
  VFLoad : ARRAY[1..2] OF LINT;
  VFFlow : ARRAY[1..2] OF LINT;
  VFValve : ARRAY[1..2] OF LINT;
  VWGross : ARRAY[1..2] OF LINT;
  AckVal : UINT := 0;
  Blk : INT;
  Configured : BOOL := FALSE;
  StartedB : ARRAY[1..3] OF BOOL;
  LastTickB : ARRAY[1..3] OF LINT;
  PeriodB : ARRAY[1..3] OF LINT;
  CapA, CapB : Capper;
  FA, FB : Filler;
  WA, WB : Weigher;
  TI : Transport;
  O : Outbound;
  (* last capper image facts used by the macro scan's availability glue *)
  CapImgReady : ARRAY[1..2] OF BOOL;
  (* replies held for the cell's next scan *)
  OutRpN, OutRpSeq, OutRpAcc, OutRpReason : INT := 0;
  InRpN, InRpSeq, InRpAcc, InRpReason : INT := 0;
  Reason, Lane, Z, M, NClaimedOut : INT;
  KB : DWORD;
  BodyIn : INT;
  PresentIn : BOOL;
  SAvailArr, SPermit : ARRAY[1..40] OF BOOL;
  OAvailArr : ARRAY[1..40] OF BOOL;
  OPresArr, OFullyArr, OApprArr, OSeatArr, OStopArr, SPresArr, SFullyArr, SApprArr, SSeatArr, SStopArr : ARRAY[1..40] OF LWORD;
  OEncArr, OBeltArr, SEncArr, SBeltArr : ARRAY[1..40] OF LREAL;
  ETagArr : ARRAY[1..2] OF INT;
  ELoadArr : ARRAY[1..2] OF LREAL;
  EClearArr, ERelArr, EStopArr : ARRAY[1..2] OF BOOL;
  WReady : BOOL;
  (* S1 W4 *)
  Ids : IdTable;
  IdF, IdV, HS : INT;
  HW : WORD;
  HB, HM : LWORD;
  IdMsgOk : BOOL;
  (* M1e-a revision 16: the code of a body that left (exit or shipment) while the motion-token item word named it *)
  TokLeft : INT := 0;
  (* S1 W5 planned stop (docs/scenarios/S1_W5_PLANNED_STOP_20261204_EN.md): 0 run, 1 stopping, 2 stopped, 3 resuming *)
  PsState, PsAck, PsRefused, PsMask, PsHeld : INT := 0;
  PStopWetHeld : BOOL := FALSE;  (* written by the wet statements of a plant program; constants in the dry program *)
  PStopWetFree : BOOL := TRUE;
END_VAR

IF Req_1 <> AckVal THEN
  VReq[1] := UINT_TO_INT(Req_1);
  VBlock[1] := UINT_TO_INT(Block_1);
  VCFlags[1] := UINT_TO_INT(CFlags_1);
  VCTokKind[1] := UINT_TO_INT(CTokKind_1);
  VCTokState[1] := UINT_TO_INT(CTokState_1);
  VCTokItem[1] := UINT_TO_INT(CTokItem_1);
  VCQTag[1] := UINT_TO_INT(CQTag_1);
  VCBodyTag[1] := UINT_TO_INT(CBodyTag_1);
  VCLidTag[1] := UINT_TO_INT(CLidTag_1);
  VCScrap[1] := UINT_TO_INT(CScrap_1);
  VCEntryTag[1] := UINT_TO_INT(CEntryTag_1);
  VCEntryTag[2] := UINT_TO_INT(CEntryTag_2);
  VCPickCand[1] := UINT_TO_INT(CPickCand_1);
  VCPickCand[2] := UINT_TO_INT(CPickCand_2);
  VCEFlags[1] := UINT_TO_INT(CEFlags_1);
  VOAvail[1] := UINT_TO_INT(OAvail_1);
  VOPres[1] := UINT_TO_DWORD(OPres_1_L) OR SHL(UINT_TO_DWORD(OPres_1_H), 16);
  VOPres[2] := UINT_TO_DWORD(OPres_2_L) OR SHL(UINT_TO_DWORD(OPres_2_H), 16);
  VOPres[3] := UINT_TO_DWORD(OPres_3_L) OR SHL(UINT_TO_DWORD(OPres_3_H), 16);
  VOPres[4] := UINT_TO_DWORD(OPres_4_L) OR SHL(UINT_TO_DWORD(OPres_4_H), 16);
  VOPres[5] := UINT_TO_DWORD(OPres_5_L) OR SHL(UINT_TO_DWORD(OPres_5_H), 16);
  VOPres[6] := UINT_TO_DWORD(OPres_6_L) OR SHL(UINT_TO_DWORD(OPres_6_H), 16);
  VOPres[7] := UINT_TO_DWORD(OPres_7_L) OR SHL(UINT_TO_DWORD(OPres_7_H), 16);
  VOPres[8] := UINT_TO_DWORD(OPres_8_L) OR SHL(UINT_TO_DWORD(OPres_8_H), 16);
  VOPres[9] := UINT_TO_DWORD(OPres_9_L) OR SHL(UINT_TO_DWORD(OPres_9_H), 16);
  VOPres[10] := UINT_TO_DWORD(OPres_10_L) OR SHL(UINT_TO_DWORD(OPres_10_H), 16);
  VOPres[11] := UINT_TO_DWORD(OPres_11_L) OR SHL(UINT_TO_DWORD(OPres_11_H), 16);
  VOPres[12] := UINT_TO_DWORD(OPres_12_L) OR SHL(UINT_TO_DWORD(OPres_12_H), 16);
  VOPres[13] := UINT_TO_DWORD(OPres_13_L) OR SHL(UINT_TO_DWORD(OPres_13_H), 16);
  VOPres[14] := UINT_TO_DWORD(OPres_14_L) OR SHL(UINT_TO_DWORD(OPres_14_H), 16);
  VOPres[15] := UINT_TO_DWORD(OPres_15_L) OR SHL(UINT_TO_DWORD(OPres_15_H), 16);
  VOPres[16] := UINT_TO_DWORD(OPres_16_L) OR SHL(UINT_TO_DWORD(OPres_16_H), 16);
  VOFully[1] := UINT_TO_DWORD(OFully_1_L) OR SHL(UINT_TO_DWORD(OFully_1_H), 16);
  VOFully[2] := UINT_TO_DWORD(OFully_2_L) OR SHL(UINT_TO_DWORD(OFully_2_H), 16);
  VOFully[3] := UINT_TO_DWORD(OFully_3_L) OR SHL(UINT_TO_DWORD(OFully_3_H), 16);
  VOFully[4] := UINT_TO_DWORD(OFully_4_L) OR SHL(UINT_TO_DWORD(OFully_4_H), 16);
  VOFully[5] := UINT_TO_DWORD(OFully_5_L) OR SHL(UINT_TO_DWORD(OFully_5_H), 16);
  VOFully[6] := UINT_TO_DWORD(OFully_6_L) OR SHL(UINT_TO_DWORD(OFully_6_H), 16);
  VOFully[7] := UINT_TO_DWORD(OFully_7_L) OR SHL(UINT_TO_DWORD(OFully_7_H), 16);
  VOFully[8] := UINT_TO_DWORD(OFully_8_L) OR SHL(UINT_TO_DWORD(OFully_8_H), 16);
  VOFully[9] := UINT_TO_DWORD(OFully_9_L) OR SHL(UINT_TO_DWORD(OFully_9_H), 16);
  VOFully[10] := UINT_TO_DWORD(OFully_10_L) OR SHL(UINT_TO_DWORD(OFully_10_H), 16);
  VOFully[11] := UINT_TO_DWORD(OFully_11_L) OR SHL(UINT_TO_DWORD(OFully_11_H), 16);
  VOFully[12] := UINT_TO_DWORD(OFully_12_L) OR SHL(UINT_TO_DWORD(OFully_12_H), 16);
  VOFully[13] := UINT_TO_DWORD(OFully_13_L) OR SHL(UINT_TO_DWORD(OFully_13_H), 16);
  VOFully[14] := UINT_TO_DWORD(OFully_14_L) OR SHL(UINT_TO_DWORD(OFully_14_H), 16);
  VOFully[15] := UINT_TO_DWORD(OFully_15_L) OR SHL(UINT_TO_DWORD(OFully_15_H), 16);
  VOFully[16] := UINT_TO_DWORD(OFully_16_L) OR SHL(UINT_TO_DWORD(OFully_16_H), 16);
  VOAppr[1] := UINT_TO_DWORD(OAppr_1_L) OR SHL(UINT_TO_DWORD(OAppr_1_H), 16);
  VOAppr[2] := UINT_TO_DWORD(OAppr_2_L) OR SHL(UINT_TO_DWORD(OAppr_2_H), 16);
  VOAppr[3] := UINT_TO_DWORD(OAppr_3_L) OR SHL(UINT_TO_DWORD(OAppr_3_H), 16);
  VOAppr[4] := UINT_TO_DWORD(OAppr_4_L) OR SHL(UINT_TO_DWORD(OAppr_4_H), 16);
  VOAppr[5] := UINT_TO_DWORD(OAppr_5_L) OR SHL(UINT_TO_DWORD(OAppr_5_H), 16);
  VOAppr[6] := UINT_TO_DWORD(OAppr_6_L) OR SHL(UINT_TO_DWORD(OAppr_6_H), 16);
  VOAppr[7] := UINT_TO_DWORD(OAppr_7_L) OR SHL(UINT_TO_DWORD(OAppr_7_H), 16);
  VOAppr[8] := UINT_TO_DWORD(OAppr_8_L) OR SHL(UINT_TO_DWORD(OAppr_8_H), 16);
  VOAppr[9] := UINT_TO_DWORD(OAppr_9_L) OR SHL(UINT_TO_DWORD(OAppr_9_H), 16);
  VOAppr[10] := UINT_TO_DWORD(OAppr_10_L) OR SHL(UINT_TO_DWORD(OAppr_10_H), 16);
  VOAppr[11] := UINT_TO_DWORD(OAppr_11_L) OR SHL(UINT_TO_DWORD(OAppr_11_H), 16);
  VOAppr[12] := UINT_TO_DWORD(OAppr_12_L) OR SHL(UINT_TO_DWORD(OAppr_12_H), 16);
  VOAppr[13] := UINT_TO_DWORD(OAppr_13_L) OR SHL(UINT_TO_DWORD(OAppr_13_H), 16);
  VOAppr[14] := UINT_TO_DWORD(OAppr_14_L) OR SHL(UINT_TO_DWORD(OAppr_14_H), 16);
  VOAppr[15] := UINT_TO_DWORD(OAppr_15_L) OR SHL(UINT_TO_DWORD(OAppr_15_H), 16);
  VOAppr[16] := UINT_TO_DWORD(OAppr_16_L) OR SHL(UINT_TO_DWORD(OAppr_16_H), 16);
  VOSeat[1] := UINT_TO_DWORD(OSeat_1_L) OR SHL(UINT_TO_DWORD(OSeat_1_H), 16);
  VOSeat[2] := UINT_TO_DWORD(OSeat_2_L) OR SHL(UINT_TO_DWORD(OSeat_2_H), 16);
  VOSeat[3] := UINT_TO_DWORD(OSeat_3_L) OR SHL(UINT_TO_DWORD(OSeat_3_H), 16);
  VOSeat[4] := UINT_TO_DWORD(OSeat_4_L) OR SHL(UINT_TO_DWORD(OSeat_4_H), 16);
  VOSeat[5] := UINT_TO_DWORD(OSeat_5_L) OR SHL(UINT_TO_DWORD(OSeat_5_H), 16);
  VOSeat[6] := UINT_TO_DWORD(OSeat_6_L) OR SHL(UINT_TO_DWORD(OSeat_6_H), 16);
  VOSeat[7] := UINT_TO_DWORD(OSeat_7_L) OR SHL(UINT_TO_DWORD(OSeat_7_H), 16);
  VOSeat[8] := UINT_TO_DWORD(OSeat_8_L) OR SHL(UINT_TO_DWORD(OSeat_8_H), 16);
  VOSeat[9] := UINT_TO_DWORD(OSeat_9_L) OR SHL(UINT_TO_DWORD(OSeat_9_H), 16);
  VOSeat[10] := UINT_TO_DWORD(OSeat_10_L) OR SHL(UINT_TO_DWORD(OSeat_10_H), 16);
  VOSeat[11] := UINT_TO_DWORD(OSeat_11_L) OR SHL(UINT_TO_DWORD(OSeat_11_H), 16);
  VOSeat[12] := UINT_TO_DWORD(OSeat_12_L) OR SHL(UINT_TO_DWORD(OSeat_12_H), 16);
  VOSeat[13] := UINT_TO_DWORD(OSeat_13_L) OR SHL(UINT_TO_DWORD(OSeat_13_H), 16);
  VOSeat[14] := UINT_TO_DWORD(OSeat_14_L) OR SHL(UINT_TO_DWORD(OSeat_14_H), 16);
  VOSeat[15] := UINT_TO_DWORD(OSeat_15_L) OR SHL(UINT_TO_DWORD(OSeat_15_H), 16);
  VOSeat[16] := UINT_TO_DWORD(OSeat_16_L) OR SHL(UINT_TO_DWORD(OSeat_16_H), 16);
  VOStop[1] := UINT_TO_DWORD(OStop_1_L) OR SHL(UINT_TO_DWORD(OStop_1_H), 16);
  VOStop[2] := UINT_TO_DWORD(OStop_2_L) OR SHL(UINT_TO_DWORD(OStop_2_H), 16);
  VOStop[3] := UINT_TO_DWORD(OStop_3_L) OR SHL(UINT_TO_DWORD(OStop_3_H), 16);
  VOStop[4] := UINT_TO_DWORD(OStop_4_L) OR SHL(UINT_TO_DWORD(OStop_4_H), 16);
  VOStop[5] := UINT_TO_DWORD(OStop_5_L) OR SHL(UINT_TO_DWORD(OStop_5_H), 16);
  VOStop[6] := UINT_TO_DWORD(OStop_6_L) OR SHL(UINT_TO_DWORD(OStop_6_H), 16);
  VOStop[7] := UINT_TO_DWORD(OStop_7_L) OR SHL(UINT_TO_DWORD(OStop_7_H), 16);
  VOStop[8] := UINT_TO_DWORD(OStop_8_L) OR SHL(UINT_TO_DWORD(OStop_8_H), 16);
  VOStop[9] := UINT_TO_DWORD(OStop_9_L) OR SHL(UINT_TO_DWORD(OStop_9_H), 16);
  VOStop[10] := UINT_TO_DWORD(OStop_10_L) OR SHL(UINT_TO_DWORD(OStop_10_H), 16);
  VOStop[11] := UINT_TO_DWORD(OStop_11_L) OR SHL(UINT_TO_DWORD(OStop_11_H), 16);
  VOStop[12] := UINT_TO_DWORD(OStop_12_L) OR SHL(UINT_TO_DWORD(OStop_12_H), 16);
  VOStop[13] := UINT_TO_DWORD(OStop_13_L) OR SHL(UINT_TO_DWORD(OStop_13_H), 16);
  VOStop[14] := UINT_TO_DWORD(OStop_14_L) OR SHL(UINT_TO_DWORD(OStop_14_H), 16);
  VOStop[15] := UINT_TO_DWORD(OStop_15_L) OR SHL(UINT_TO_DWORD(OStop_15_H), 16);
  VOStop[16] := UINT_TO_DWORD(OStop_16_L) OR SHL(UINT_TO_DWORD(OStop_16_H), 16);
  VKBody[1] := UINT_TO_INT(KBody_1);
  VKBody[2] := UINT_TO_INT(KBody_2);
  VKSrcLid[1] := UINT_TO_INT(KSrcLid_1);
  VKSrcLid[2] := UINT_TO_INT(KSrcLid_2);
  VKLid[1] := UINT_TO_INT(KLid_1);
  VKLid[2] := UINT_TO_INT(KLid_2);
  VKBits[1] := UINT_TO_DWORD(KBits_1_L) OR SHL(UINT_TO_DWORD(KBits_1_H), 16);
  VKBits[2] := UINT_TO_DWORD(KBits_2_L) OR SHL(UINT_TO_DWORD(KBits_2_H), 16);
  VKExit[1] := UINT_TO_INT(KExit_1);
  VKExit[2] := UINT_TO_INT(KExit_2);
  VSAvail[1] := UINT_TO_DWORD(SAvail_1_L) OR SHL(UINT_TO_DWORD(SAvail_1_H), 16);
  VSPres[1] := UINT_TO_DWORD(SPres_1_L) OR SHL(UINT_TO_DWORD(SPres_1_H), 16);
  VSPres[2] := UINT_TO_DWORD(SPres_2_L) OR SHL(UINT_TO_DWORD(SPres_2_H), 16);
  VSPres[3] := UINT_TO_DWORD(SPres_3_L) OR SHL(UINT_TO_DWORD(SPres_3_H), 16);
  VSPres[4] := UINT_TO_DWORD(SPres_4_L) OR SHL(UINT_TO_DWORD(SPres_4_H), 16);
  VSPres[5] := UINT_TO_DWORD(SPres_5_L) OR SHL(UINT_TO_DWORD(SPres_5_H), 16);
  VSPres[6] := UINT_TO_DWORD(SPres_6_L) OR SHL(UINT_TO_DWORD(SPres_6_H), 16);
  VSPres[7] := UINT_TO_DWORD(SPres_7_L) OR SHL(UINT_TO_DWORD(SPres_7_H), 16);
  VSPres[8] := UINT_TO_DWORD(SPres_8_L) OR SHL(UINT_TO_DWORD(SPres_8_H), 16);
  VSPres[9] := UINT_TO_DWORD(SPres_9_L) OR SHL(UINT_TO_DWORD(SPres_9_H), 16);
  VSPres[10] := UINT_TO_DWORD(SPres_10_L) OR SHL(UINT_TO_DWORD(SPres_10_H), 16);
  VSPres[11] := UINT_TO_DWORD(SPres_11_L) OR SHL(UINT_TO_DWORD(SPres_11_H), 16);
  VSPres[12] := UINT_TO_DWORD(SPres_12_L) OR SHL(UINT_TO_DWORD(SPres_12_H), 16);
  VSPres[13] := UINT_TO_DWORD(SPres_13_L) OR SHL(UINT_TO_DWORD(SPres_13_H), 16);
  VSPres[14] := UINT_TO_DWORD(SPres_14_L) OR SHL(UINT_TO_DWORD(SPres_14_H), 16);
  VSPres[15] := UINT_TO_DWORD(SPres_15_L) OR SHL(UINT_TO_DWORD(SPres_15_H), 16);
  VSPres[16] := UINT_TO_DWORD(SPres_16_L) OR SHL(UINT_TO_DWORD(SPres_16_H), 16);
  VSPres[17] := UINT_TO_DWORD(SPres_17_L) OR SHL(UINT_TO_DWORD(SPres_17_H), 16);
  VSPres[18] := UINT_TO_DWORD(SPres_18_L) OR SHL(UINT_TO_DWORD(SPres_18_H), 16);
  VSPres[19] := UINT_TO_DWORD(SPres_19_L) OR SHL(UINT_TO_DWORD(SPres_19_H), 16);
  VSPres[20] := UINT_TO_DWORD(SPres_20_L) OR SHL(UINT_TO_DWORD(SPres_20_H), 16);
  VSPres[21] := UINT_TO_DWORD(SPres_21_L) OR SHL(UINT_TO_DWORD(SPres_21_H), 16);
  VSPres[22] := UINT_TO_DWORD(SPres_22_L) OR SHL(UINT_TO_DWORD(SPres_22_H), 16);
  VSPres[23] := UINT_TO_DWORD(SPres_23_L) OR SHL(UINT_TO_DWORD(SPres_23_H), 16);
  VSPres[24] := UINT_TO_DWORD(SPres_24_L) OR SHL(UINT_TO_DWORD(SPres_24_H), 16);
  VSPres[25] := UINT_TO_DWORD(SPres_25_L) OR SHL(UINT_TO_DWORD(SPres_25_H), 16);
  VSPres[26] := UINT_TO_DWORD(SPres_26_L) OR SHL(UINT_TO_DWORD(SPres_26_H), 16);
  VSPres[27] := UINT_TO_DWORD(SPres_27_L) OR SHL(UINT_TO_DWORD(SPres_27_H), 16);
  VSPres[28] := UINT_TO_DWORD(SPres_28_L) OR SHL(UINT_TO_DWORD(SPres_28_H), 16);
  VSPres[29] := UINT_TO_DWORD(SPres_29_L) OR SHL(UINT_TO_DWORD(SPres_29_H), 16);
  VSPres[30] := UINT_TO_DWORD(SPres_30_L) OR SHL(UINT_TO_DWORD(SPres_30_H), 16);
  VSPres[31] := UINT_TO_DWORD(SPres_31_L) OR SHL(UINT_TO_DWORD(SPres_31_H), 16);
  VSPres[32] := UINT_TO_DWORD(SPres_32_L) OR SHL(UINT_TO_DWORD(SPres_32_H), 16);
  VSFully[1] := UINT_TO_DWORD(SFully_1_L) OR SHL(UINT_TO_DWORD(SFully_1_H), 16);
  VSFully[2] := UINT_TO_DWORD(SFully_2_L) OR SHL(UINT_TO_DWORD(SFully_2_H), 16);
  VSFully[3] := UINT_TO_DWORD(SFully_3_L) OR SHL(UINT_TO_DWORD(SFully_3_H), 16);
  VSFully[4] := UINT_TO_DWORD(SFully_4_L) OR SHL(UINT_TO_DWORD(SFully_4_H), 16);
  VSFully[5] := UINT_TO_DWORD(SFully_5_L) OR SHL(UINT_TO_DWORD(SFully_5_H), 16);
  VSFully[6] := UINT_TO_DWORD(SFully_6_L) OR SHL(UINT_TO_DWORD(SFully_6_H), 16);
  VSFully[7] := UINT_TO_DWORD(SFully_7_L) OR SHL(UINT_TO_DWORD(SFully_7_H), 16);
  VSFully[8] := UINT_TO_DWORD(SFully_8_L) OR SHL(UINT_TO_DWORD(SFully_8_H), 16);
  VSFully[9] := UINT_TO_DWORD(SFully_9_L) OR SHL(UINT_TO_DWORD(SFully_9_H), 16);
  VSFully[10] := UINT_TO_DWORD(SFully_10_L) OR SHL(UINT_TO_DWORD(SFully_10_H), 16);
  VSFully[11] := UINT_TO_DWORD(SFully_11_L) OR SHL(UINT_TO_DWORD(SFully_11_H), 16);
  VSFully[12] := UINT_TO_DWORD(SFully_12_L) OR SHL(UINT_TO_DWORD(SFully_12_H), 16);
  VSFully[13] := UINT_TO_DWORD(SFully_13_L) OR SHL(UINT_TO_DWORD(SFully_13_H), 16);
  VSFully[14] := UINT_TO_DWORD(SFully_14_L) OR SHL(UINT_TO_DWORD(SFully_14_H), 16);
  VSFully[15] := UINT_TO_DWORD(SFully_15_L) OR SHL(UINT_TO_DWORD(SFully_15_H), 16);
  VSFully[16] := UINT_TO_DWORD(SFully_16_L) OR SHL(UINT_TO_DWORD(SFully_16_H), 16);
  VSFully[17] := UINT_TO_DWORD(SFully_17_L) OR SHL(UINT_TO_DWORD(SFully_17_H), 16);
  VSFully[18] := UINT_TO_DWORD(SFully_18_L) OR SHL(UINT_TO_DWORD(SFully_18_H), 16);
  VSFully[19] := UINT_TO_DWORD(SFully_19_L) OR SHL(UINT_TO_DWORD(SFully_19_H), 16);
  VSFully[20] := UINT_TO_DWORD(SFully_20_L) OR SHL(UINT_TO_DWORD(SFully_20_H), 16);
  VSFully[21] := UINT_TO_DWORD(SFully_21_L) OR SHL(UINT_TO_DWORD(SFully_21_H), 16);
  VSFully[22] := UINT_TO_DWORD(SFully_22_L) OR SHL(UINT_TO_DWORD(SFully_22_H), 16);
  VSFully[23] := UINT_TO_DWORD(SFully_23_L) OR SHL(UINT_TO_DWORD(SFully_23_H), 16);
  VSFully[24] := UINT_TO_DWORD(SFully_24_L) OR SHL(UINT_TO_DWORD(SFully_24_H), 16);
  VSFully[25] := UINT_TO_DWORD(SFully_25_L) OR SHL(UINT_TO_DWORD(SFully_25_H), 16);
  VSFully[26] := UINT_TO_DWORD(SFully_26_L) OR SHL(UINT_TO_DWORD(SFully_26_H), 16);
  VSFully[27] := UINT_TO_DWORD(SFully_27_L) OR SHL(UINT_TO_DWORD(SFully_27_H), 16);
  VSFully[28] := UINT_TO_DWORD(SFully_28_L) OR SHL(UINT_TO_DWORD(SFully_28_H), 16);
  VSFully[29] := UINT_TO_DWORD(SFully_29_L) OR SHL(UINT_TO_DWORD(SFully_29_H), 16);
  VSFully[30] := UINT_TO_DWORD(SFully_30_L) OR SHL(UINT_TO_DWORD(SFully_30_H), 16);
  VSFully[31] := UINT_TO_DWORD(SFully_31_L) OR SHL(UINT_TO_DWORD(SFully_31_H), 16);
  VSFully[32] := UINT_TO_DWORD(SFully_32_L) OR SHL(UINT_TO_DWORD(SFully_32_H), 16);
  VSAppr[1] := UINT_TO_DWORD(SAppr_1_L) OR SHL(UINT_TO_DWORD(SAppr_1_H), 16);
  VSAppr[2] := UINT_TO_DWORD(SAppr_2_L) OR SHL(UINT_TO_DWORD(SAppr_2_H), 16);
  VSAppr[3] := UINT_TO_DWORD(SAppr_3_L) OR SHL(UINT_TO_DWORD(SAppr_3_H), 16);
  VSAppr[4] := UINT_TO_DWORD(SAppr_4_L) OR SHL(UINT_TO_DWORD(SAppr_4_H), 16);
  VSAppr[5] := UINT_TO_DWORD(SAppr_5_L) OR SHL(UINT_TO_DWORD(SAppr_5_H), 16);
  VSAppr[6] := UINT_TO_DWORD(SAppr_6_L) OR SHL(UINT_TO_DWORD(SAppr_6_H), 16);
  VSAppr[7] := UINT_TO_DWORD(SAppr_7_L) OR SHL(UINT_TO_DWORD(SAppr_7_H), 16);
  VSAppr[8] := UINT_TO_DWORD(SAppr_8_L) OR SHL(UINT_TO_DWORD(SAppr_8_H), 16);
  VSAppr[9] := UINT_TO_DWORD(SAppr_9_L) OR SHL(UINT_TO_DWORD(SAppr_9_H), 16);
  VSAppr[10] := UINT_TO_DWORD(SAppr_10_L) OR SHL(UINT_TO_DWORD(SAppr_10_H), 16);
  VSAppr[11] := UINT_TO_DWORD(SAppr_11_L) OR SHL(UINT_TO_DWORD(SAppr_11_H), 16);
  VSAppr[12] := UINT_TO_DWORD(SAppr_12_L) OR SHL(UINT_TO_DWORD(SAppr_12_H), 16);
  VSAppr[13] := UINT_TO_DWORD(SAppr_13_L) OR SHL(UINT_TO_DWORD(SAppr_13_H), 16);
  VSAppr[14] := UINT_TO_DWORD(SAppr_14_L) OR SHL(UINT_TO_DWORD(SAppr_14_H), 16);
  VSAppr[15] := UINT_TO_DWORD(SAppr_15_L) OR SHL(UINT_TO_DWORD(SAppr_15_H), 16);
  VSAppr[16] := UINT_TO_DWORD(SAppr_16_L) OR SHL(UINT_TO_DWORD(SAppr_16_H), 16);
  VSAppr[17] := UINT_TO_DWORD(SAppr_17_L) OR SHL(UINT_TO_DWORD(SAppr_17_H), 16);
  VSAppr[18] := UINT_TO_DWORD(SAppr_18_L) OR SHL(UINT_TO_DWORD(SAppr_18_H), 16);
  VSAppr[19] := UINT_TO_DWORD(SAppr_19_L) OR SHL(UINT_TO_DWORD(SAppr_19_H), 16);
  VSAppr[20] := UINT_TO_DWORD(SAppr_20_L) OR SHL(UINT_TO_DWORD(SAppr_20_H), 16);
  VSAppr[21] := UINT_TO_DWORD(SAppr_21_L) OR SHL(UINT_TO_DWORD(SAppr_21_H), 16);
  VSAppr[22] := UINT_TO_DWORD(SAppr_22_L) OR SHL(UINT_TO_DWORD(SAppr_22_H), 16);
  VSAppr[23] := UINT_TO_DWORD(SAppr_23_L) OR SHL(UINT_TO_DWORD(SAppr_23_H), 16);
  VSAppr[24] := UINT_TO_DWORD(SAppr_24_L) OR SHL(UINT_TO_DWORD(SAppr_24_H), 16);
  VSAppr[25] := UINT_TO_DWORD(SAppr_25_L) OR SHL(UINT_TO_DWORD(SAppr_25_H), 16);
  VSAppr[26] := UINT_TO_DWORD(SAppr_26_L) OR SHL(UINT_TO_DWORD(SAppr_26_H), 16);
  VSAppr[27] := UINT_TO_DWORD(SAppr_27_L) OR SHL(UINT_TO_DWORD(SAppr_27_H), 16);
  VSAppr[28] := UINT_TO_DWORD(SAppr_28_L) OR SHL(UINT_TO_DWORD(SAppr_28_H), 16);
  VSAppr[29] := UINT_TO_DWORD(SAppr_29_L) OR SHL(UINT_TO_DWORD(SAppr_29_H), 16);
  VSAppr[30] := UINT_TO_DWORD(SAppr_30_L) OR SHL(UINT_TO_DWORD(SAppr_30_H), 16);
  VSAppr[31] := UINT_TO_DWORD(SAppr_31_L) OR SHL(UINT_TO_DWORD(SAppr_31_H), 16);
  VSAppr[32] := UINT_TO_DWORD(SAppr_32_L) OR SHL(UINT_TO_DWORD(SAppr_32_H), 16);
  VSSeat[1] := UINT_TO_DWORD(SSeat_1_L) OR SHL(UINT_TO_DWORD(SSeat_1_H), 16);
  VSSeat[2] := UINT_TO_DWORD(SSeat_2_L) OR SHL(UINT_TO_DWORD(SSeat_2_H), 16);
  VSSeat[3] := UINT_TO_DWORD(SSeat_3_L) OR SHL(UINT_TO_DWORD(SSeat_3_H), 16);
  VSSeat[4] := UINT_TO_DWORD(SSeat_4_L) OR SHL(UINT_TO_DWORD(SSeat_4_H), 16);
  VSSeat[5] := UINT_TO_DWORD(SSeat_5_L) OR SHL(UINT_TO_DWORD(SSeat_5_H), 16);
  VSSeat[6] := UINT_TO_DWORD(SSeat_6_L) OR SHL(UINT_TO_DWORD(SSeat_6_H), 16);
  VSSeat[7] := UINT_TO_DWORD(SSeat_7_L) OR SHL(UINT_TO_DWORD(SSeat_7_H), 16);
  VSSeat[8] := UINT_TO_DWORD(SSeat_8_L) OR SHL(UINT_TO_DWORD(SSeat_8_H), 16);
  VSSeat[9] := UINT_TO_DWORD(SSeat_9_L) OR SHL(UINT_TO_DWORD(SSeat_9_H), 16);
  VSSeat[10] := UINT_TO_DWORD(SSeat_10_L) OR SHL(UINT_TO_DWORD(SSeat_10_H), 16);
  VSSeat[11] := UINT_TO_DWORD(SSeat_11_L) OR SHL(UINT_TO_DWORD(SSeat_11_H), 16);
  VSSeat[12] := UINT_TO_DWORD(SSeat_12_L) OR SHL(UINT_TO_DWORD(SSeat_12_H), 16);
  VSSeat[13] := UINT_TO_DWORD(SSeat_13_L) OR SHL(UINT_TO_DWORD(SSeat_13_H), 16);
  VSSeat[14] := UINT_TO_DWORD(SSeat_14_L) OR SHL(UINT_TO_DWORD(SSeat_14_H), 16);
  VSSeat[15] := UINT_TO_DWORD(SSeat_15_L) OR SHL(UINT_TO_DWORD(SSeat_15_H), 16);
  VSSeat[16] := UINT_TO_DWORD(SSeat_16_L) OR SHL(UINT_TO_DWORD(SSeat_16_H), 16);
  VSSeat[17] := UINT_TO_DWORD(SSeat_17_L) OR SHL(UINT_TO_DWORD(SSeat_17_H), 16);
  VSSeat[18] := UINT_TO_DWORD(SSeat_18_L) OR SHL(UINT_TO_DWORD(SSeat_18_H), 16);
  VSSeat[19] := UINT_TO_DWORD(SSeat_19_L) OR SHL(UINT_TO_DWORD(SSeat_19_H), 16);
  VSSeat[20] := UINT_TO_DWORD(SSeat_20_L) OR SHL(UINT_TO_DWORD(SSeat_20_H), 16);
  VSSeat[21] := UINT_TO_DWORD(SSeat_21_L) OR SHL(UINT_TO_DWORD(SSeat_21_H), 16);
  VSSeat[22] := UINT_TO_DWORD(SSeat_22_L) OR SHL(UINT_TO_DWORD(SSeat_22_H), 16);
  VSSeat[23] := UINT_TO_DWORD(SSeat_23_L) OR SHL(UINT_TO_DWORD(SSeat_23_H), 16);
  VSSeat[24] := UINT_TO_DWORD(SSeat_24_L) OR SHL(UINT_TO_DWORD(SSeat_24_H), 16);
  VSSeat[25] := UINT_TO_DWORD(SSeat_25_L) OR SHL(UINT_TO_DWORD(SSeat_25_H), 16);
  VSSeat[26] := UINT_TO_DWORD(SSeat_26_L) OR SHL(UINT_TO_DWORD(SSeat_26_H), 16);
  VSSeat[27] := UINT_TO_DWORD(SSeat_27_L) OR SHL(UINT_TO_DWORD(SSeat_27_H), 16);
  VSSeat[28] := UINT_TO_DWORD(SSeat_28_L) OR SHL(UINT_TO_DWORD(SSeat_28_H), 16);
  VSSeat[29] := UINT_TO_DWORD(SSeat_29_L) OR SHL(UINT_TO_DWORD(SSeat_29_H), 16);
  VSSeat[30] := UINT_TO_DWORD(SSeat_30_L) OR SHL(UINT_TO_DWORD(SSeat_30_H), 16);
  VSSeat[31] := UINT_TO_DWORD(SSeat_31_L) OR SHL(UINT_TO_DWORD(SSeat_31_H), 16);
  VSSeat[32] := UINT_TO_DWORD(SSeat_32_L) OR SHL(UINT_TO_DWORD(SSeat_32_H), 16);
  VSStop[1] := UINT_TO_DWORD(SStop_1_L) OR SHL(UINT_TO_DWORD(SStop_1_H), 16);
  VSStop[2] := UINT_TO_DWORD(SStop_2_L) OR SHL(UINT_TO_DWORD(SStop_2_H), 16);
  VSStop[3] := UINT_TO_DWORD(SStop_3_L) OR SHL(UINT_TO_DWORD(SStop_3_H), 16);
  VSStop[4] := UINT_TO_DWORD(SStop_4_L) OR SHL(UINT_TO_DWORD(SStop_4_H), 16);
  VSStop[5] := UINT_TO_DWORD(SStop_5_L) OR SHL(UINT_TO_DWORD(SStop_5_H), 16);
  VSStop[6] := UINT_TO_DWORD(SStop_6_L) OR SHL(UINT_TO_DWORD(SStop_6_H), 16);
  VSStop[7] := UINT_TO_DWORD(SStop_7_L) OR SHL(UINT_TO_DWORD(SStop_7_H), 16);
  VSStop[8] := UINT_TO_DWORD(SStop_8_L) OR SHL(UINT_TO_DWORD(SStop_8_H), 16);
  VSStop[9] := UINT_TO_DWORD(SStop_9_L) OR SHL(UINT_TO_DWORD(SStop_9_H), 16);
  VSStop[10] := UINT_TO_DWORD(SStop_10_L) OR SHL(UINT_TO_DWORD(SStop_10_H), 16);
  VSStop[11] := UINT_TO_DWORD(SStop_11_L) OR SHL(UINT_TO_DWORD(SStop_11_H), 16);
  VSStop[12] := UINT_TO_DWORD(SStop_12_L) OR SHL(UINT_TO_DWORD(SStop_12_H), 16);
  VSStop[13] := UINT_TO_DWORD(SStop_13_L) OR SHL(UINT_TO_DWORD(SStop_13_H), 16);
  VSStop[14] := UINT_TO_DWORD(SStop_14_L) OR SHL(UINT_TO_DWORD(SStop_14_H), 16);
  VSStop[15] := UINT_TO_DWORD(SStop_15_L) OR SHL(UINT_TO_DWORD(SStop_15_H), 16);
  VSStop[16] := UINT_TO_DWORD(SStop_16_L) OR SHL(UINT_TO_DWORD(SStop_16_H), 16);
  VSStop[17] := UINT_TO_DWORD(SStop_17_L) OR SHL(UINT_TO_DWORD(SStop_17_H), 16);
  VSStop[18] := UINT_TO_DWORD(SStop_18_L) OR SHL(UINT_TO_DWORD(SStop_18_H), 16);
  VSStop[19] := UINT_TO_DWORD(SStop_19_L) OR SHL(UINT_TO_DWORD(SStop_19_H), 16);
  VSStop[20] := UINT_TO_DWORD(SStop_20_L) OR SHL(UINT_TO_DWORD(SStop_20_H), 16);
  VSStop[21] := UINT_TO_DWORD(SStop_21_L) OR SHL(UINT_TO_DWORD(SStop_21_H), 16);
  VSStop[22] := UINT_TO_DWORD(SStop_22_L) OR SHL(UINT_TO_DWORD(SStop_22_H), 16);
  VSStop[23] := UINT_TO_DWORD(SStop_23_L) OR SHL(UINT_TO_DWORD(SStop_23_H), 16);
  VSStop[24] := UINT_TO_DWORD(SStop_24_L) OR SHL(UINT_TO_DWORD(SStop_24_H), 16);
  VSStop[25] := UINT_TO_DWORD(SStop_25_L) OR SHL(UINT_TO_DWORD(SStop_25_H), 16);
  VSStop[26] := UINT_TO_DWORD(SStop_26_L) OR SHL(UINT_TO_DWORD(SStop_26_H), 16);
  VSStop[27] := UINT_TO_DWORD(SStop_27_L) OR SHL(UINT_TO_DWORD(SStop_27_H), 16);
  VSStop[28] := UINT_TO_DWORD(SStop_28_L) OR SHL(UINT_TO_DWORD(SStop_28_H), 16);
  VSStop[29] := UINT_TO_DWORD(SStop_29_L) OR SHL(UINT_TO_DWORD(SStop_29_H), 16);
  VSStop[30] := UINT_TO_DWORD(SStop_30_L) OR SHL(UINT_TO_DWORD(SStop_30_H), 16);
  VSStop[31] := UINT_TO_DWORD(SStop_31_L) OR SHL(UINT_TO_DWORD(SStop_31_H), 16);
  VSStop[32] := UINT_TO_DWORD(SStop_32_L) OR SHL(UINT_TO_DWORD(SStop_32_H), 16);
  VFItem[1] := UINT_TO_INT(FItem_1);
  VFItem[2] := UINT_TO_INT(FItem_2);
  VFBits[1] := UINT_TO_INT(FBits_1);
  VFBits[2] := UINT_TO_INT(FBits_2);
  VWBody[1] := UINT_TO_INT(WBody_1);
  VWBody[2] := UINT_TO_INT(WBody_2);
  VWBits[1] := UINT_TO_INT(WBits_1);
  VWBits[2] := UINT_TO_INT(WBits_2);
  VPickClear[1] := UINT_TO_INT(PickClear_1);
  VORecSeq[1] := UINT_TO_INT(ORecSeq_1);
  VORecItem[1] := UINT_TO_INT(ORecItem_1);
  VORecOutcome[1] := UINT_TO_INT(ORecOutcome_1);
  VOColPause[1] := UINT_TO_INT(OColPause_1);
  VIdExit[1] := UINT_TO_INT(IdExit_1);
  VOHi[1] := UINT_TO_INT(OHi_1);
  VOHi[2] := UINT_TO_INT(OHi_2);
  VOHi[3] := UINT_TO_INT(OHi_3);
  VOHi[4] := UINT_TO_INT(OHi_4);
  VOHi[5] := UINT_TO_INT(OHi_5);
  VOHi[6] := UINT_TO_INT(OHi_6);
  VOHi[7] := UINT_TO_INT(OHi_7);
  VOHi[8] := UINT_TO_INT(OHi_8);
  VOHi[9] := UINT_TO_INT(OHi_9);
  VOHi[10] := UINT_TO_INT(OHi_10);
  VOHi[11] := UINT_TO_INT(OHi_11);
  VOHi[12] := UINT_TO_INT(OHi_12);
  VOHi[13] := UINT_TO_INT(OHi_13);
  VOHi[14] := UINT_TO_INT(OHi_14);
  VOHi[15] := UINT_TO_INT(OHi_15);
  VOHi[16] := UINT_TO_INT(OHi_16);
  VIdBind[1] := UINT_TO_INT(IdBind_1);
  VIdBind[2] := UINT_TO_INT(IdBind_2);
  VSHi[1] := UINT_TO_INT(SHi_1);
  VSHi[2] := UINT_TO_INT(SHi_2);
  VSHi[3] := UINT_TO_INT(SHi_3);
  VSHi[4] := UINT_TO_INT(SHi_4);
  VSHi[5] := UINT_TO_INT(SHi_5);
  VSHi[6] := UINT_TO_INT(SHi_6);
  VSHi[7] := UINT_TO_INT(SHi_7);
  VSHi[8] := UINT_TO_INT(SHi_8);
  VSHi[9] := UINT_TO_INT(SHi_9);
  VSHi[10] := UINT_TO_INT(SHi_10);
  VSHi[11] := UINT_TO_INT(SHi_11);
  VSHi[12] := UINT_TO_INT(SHi_12);
  VSHi[13] := UINT_TO_INT(SHi_13);
  VSHi[14] := UINT_TO_INT(SHi_14);
  VSHi[15] := UINT_TO_INT(SHi_15);
  VSHi[16] := UINT_TO_INT(SHi_16);
  VSHi[17] := UINT_TO_INT(SHi_17);
  VSHi[18] := UINT_TO_INT(SHi_18);
  VSHi[19] := UINT_TO_INT(SHi_19);
  VSHi[20] := UINT_TO_INT(SHi_20);
  VSHi[21] := UINT_TO_INT(SHi_21);
  VSHi[22] := UINT_TO_INT(SHi_22);
  VSHi[23] := UINT_TO_INT(SHi_23);
  VSHi[24] := UINT_TO_INT(SHi_24);
  VSHi[25] := UINT_TO_INT(SHi_25);
  VSHi[26] := UINT_TO_INT(SHi_26);
  VSHi[27] := UINT_TO_INT(SHi_27);
  VSHi[28] := UINT_TO_INT(SHi_28);
  VSHi[29] := UINT_TO_INT(SHi_29);
  VSHi[30] := UINT_TO_INT(SHi_30);
  VSHi[31] := UINT_TO_INT(SHi_31);
  VSHi[32] := UINT_TO_INT(SHi_32);
  VPStopSeq[1] := UINT_TO_INT(PStopSeq_1);
  VPStopCmd[1] := UINT_TO_INT(PStopCmd_1);
  VTick[1] := Tick_1;
  VCGripLoad[1] := CGripLoad_1;
  VCQLoad[1] := CQLoad_1;
  VCProof[1] := CProof_1;
  VCProof[2] := CProof_2;
  VCProof[3] := CProof_3;
  VCProof[4] := CProof_4;
  VCProof[5] := CProof_5;
  VCProof[6] := CProof_6;
  VCProof[7] := CProof_7;
  VCProof[8] := CProof_8;
  VCProof[9] := CProof_9;
  VCProof[10] := CProof_10;
  VCProof[11] := CProof_11;
  VCProof[12] := CProof_12;
  VCProof[13] := CProof_13;
  VCProof[14] := CProof_14;
  VCProof[15] := CProof_15;
  VCProof[16] := CProof_16;
  VCProof[17] := CProof_17;
  VCProof[18] := CProof_18;
  VCProof[19] := CProof_19;
  VCProof[20] := CProof_20;
  VCProof[21] := CProof_21;
  VCEntryLoad[1] := CEntryLoad_1;
  VCEntryLoad[2] := CEntryLoad_2;
  VOEnc[1] := OEnc_1;
  VOEnc[2] := OEnc_2;
  VOEnc[3] := OEnc_3;
  VOEnc[4] := OEnc_4;
  VOEnc[5] := OEnc_5;
  VOEnc[6] := OEnc_6;
  VOEnc[7] := OEnc_7;
  VOEnc[8] := OEnc_8;
  VOEnc[9] := OEnc_9;
  VOEnc[10] := OEnc_10;
  VOEnc[11] := OEnc_11;
  VOEnc[12] := OEnc_12;
  VOEnc[13] := OEnc_13;
  VOEnc[14] := OEnc_14;
  VOEnc[15] := OEnc_15;
  VOEnc[16] := OEnc_16;
  VOBelt[1] := OBelt_1;
  VOBelt[2] := OBelt_2;
  VOBelt[3] := OBelt_3;
  VOBelt[4] := OBelt_4;
  VOBelt[5] := OBelt_5;
  VOBelt[6] := OBelt_6;
  VOBelt[7] := OBelt_7;
  VOBelt[8] := OBelt_8;
  VOBelt[9] := OBelt_9;
  VOBelt[10] := OBelt_10;
  VOBelt[11] := OBelt_11;
  VOBelt[12] := OBelt_12;
  VOBelt[13] := OBelt_13;
  VOBelt[14] := OBelt_14;
  VOBelt[15] := OBelt_15;
  VOBelt[16] := OBelt_16;
  VKPress[1] := KPress_1;
  VKPress[2] := KPress_2;
  VSEnc[1] := SEnc_1;
  VSEnc[2] := SEnc_2;
  VSEnc[3] := SEnc_3;
  VSEnc[4] := SEnc_4;
  VSEnc[5] := SEnc_5;
  VSEnc[6] := SEnc_6;
  VSEnc[7] := SEnc_7;
  VSEnc[8] := SEnc_8;
  VSEnc[9] := SEnc_9;
  VSEnc[10] := SEnc_10;
  VSEnc[11] := SEnc_11;
  VSEnc[12] := SEnc_12;
  VSEnc[13] := SEnc_13;
  VSEnc[14] := SEnc_14;
  VSEnc[15] := SEnc_15;
  VSEnc[16] := SEnc_16;
  VSEnc[17] := SEnc_17;
  VSEnc[18] := SEnc_18;
  VSEnc[19] := SEnc_19;
  VSEnc[20] := SEnc_20;
  VSEnc[21] := SEnc_21;
  VSEnc[22] := SEnc_22;
  VSEnc[23] := SEnc_23;
  VSEnc[24] := SEnc_24;
  VSEnc[25] := SEnc_25;
  VSEnc[26] := SEnc_26;
  VSEnc[27] := SEnc_27;
  VSEnc[28] := SEnc_28;
  VSEnc[29] := SEnc_29;
  VSEnc[30] := SEnc_30;
  VSEnc[31] := SEnc_31;
  VSEnc[32] := SEnc_32;
  VSBelt[1] := SBelt_1;
  VSBelt[2] := SBelt_2;
  VSBelt[3] := SBelt_3;
  VSBelt[4] := SBelt_4;
  VSBelt[5] := SBelt_5;
  VSBelt[6] := SBelt_6;
  VSBelt[7] := SBelt_7;
  VSBelt[8] := SBelt_8;
  VSBelt[9] := SBelt_9;
  VSBelt[10] := SBelt_10;
  VSBelt[11] := SBelt_11;
  VSBelt[12] := SBelt_12;
  VSBelt[13] := SBelt_13;
  VSBelt[14] := SBelt_14;
  VSBelt[15] := SBelt_15;
  VSBelt[16] := SBelt_16;
  VSBelt[17] := SBelt_17;
  VSBelt[18] := SBelt_18;
  VSBelt[19] := SBelt_19;
  VSBelt[20] := SBelt_20;
  VSBelt[21] := SBelt_21;
  VSBelt[22] := SBelt_22;
  VSBelt[23] := SBelt_23;
  VSBelt[24] := SBelt_24;
  VSBelt[25] := SBelt_25;
  VSBelt[26] := SBelt_26;
  VSBelt[27] := SBelt_27;
  VSBelt[28] := SBelt_28;
  VSBelt[29] := SBelt_29;
  VSBelt[30] := SBelt_30;
  VSBelt[31] := SBelt_31;
  VSBelt[32] := SBelt_32;
  VFLoad[1] := FLoad_1;
  VFLoad[2] := FLoad_2;
  VFFlow[1] := FFlow_1;
  VFFlow[2] := FFlow_2;
  VFValve[1] := FValve_1;
  VFValve[2] := FValve_2;
  VWGross[1] := WGross_1;
  VWGross[2] := WGross_2;
  Blk := VBlock[1];
  Tick := VTick[1];
  IF NOT Configured THEN
    PeriodB[1] := 30; PeriodB[2] := 30; PeriodB[3] := 60;
    Ids.Configure(PerLane := 9);
    TI.Configure(Count := 32, AnchorM := 0.052, AccelM := 0.1, Scan := 0.1);
    TI.Zone(Z := 1, OrderPos := 1, NextZone := 2, SpeedLimit := 0.04, HoldTicks := 0, ExternalSource := TRUE);
    TI.Zone(Z := 2, OrderPos := 2, NextZone := 3, SpeedLimit := 0.04, HoldTicks := 0, ExternalSource := TRUE);
    TI.Zone(Z := 3, OrderPos := 3, NextZone := 4, SpeedLimit := 0.04, HoldTicks := 0, ExternalSource := TRUE);
    TI.Zone(Z := 4, OrderPos := 4, NextZone := 5, SpeedLimit := 0.04, HoldTicks := 0, ExternalSource := TRUE);
    TI.Zone(Z := 5, OrderPos := 5, NextZone := 6, SpeedLimit := 0.04, HoldTicks := 0, ExternalSource := TRUE);
    TI.Zone(Z := 6, OrderPos := 6, NextZone := 7, SpeedLimit := 0.04, HoldTicks := 0, ExternalSource := TRUE);
    TI.Zone(Z := 7, OrderPos := 7, NextZone := 8, SpeedLimit := 0.04, HoldTicks := 0, ExternalSource := TRUE);
    TI.Zone(Z := 8, OrderPos := 8, NextZone := 9, SpeedLimit := 0.04, HoldTicks := 0, ExternalSource := TRUE);
    TI.Zone(Z := 9, OrderPos := 9, NextZone := 10, SpeedLimit := 0.04, HoldTicks := 0, ExternalSource := TRUE);
    TI.Zone(Z := 10, OrderPos := 10, NextZone := 11, SpeedLimit := 0.04, HoldTicks := 0, ExternalSource := FALSE);
    TI.Zone(Z := 11, OrderPos := 11, NextZone := 12, SpeedLimit := 0.04, HoldTicks := 600, ExternalSource := FALSE);
    TI.Zone(Z := 12, OrderPos := 12, NextZone := 13, SpeedLimit := 0.04, HoldTicks := 600, ExternalSource := FALSE);
    TI.Zone(Z := 13, OrderPos := 13, NextZone := 14, SpeedLimit := 0.04, HoldTicks := 300, ExternalSource := FALSE);
    TI.Zone(Z := 14, OrderPos := 14, NextZone := 15, SpeedLimit := 0.04, HoldTicks := 0, ExternalSource := FALSE);
    TI.Zone(Z := 15, OrderPos := 15, NextZone := 16, SpeedLimit := 0.04, HoldTicks := 0, ExternalSource := FALSE);
    TI.Zone(Z := 16, OrderPos := 16, NextZone := 0, SpeedLimit := 0.04, HoldTicks := 0, ExternalSource := FALSE);
    TI.Zone(Z := 17, OrderPos := 17, NextZone := 18, SpeedLimit := 0.04, HoldTicks := 0, ExternalSource := TRUE);
    TI.Zone(Z := 18, OrderPos := 18, NextZone := 19, SpeedLimit := 0.04, HoldTicks := 0, ExternalSource := TRUE);
    TI.Zone(Z := 19, OrderPos := 19, NextZone := 20, SpeedLimit := 0.04, HoldTicks := 0, ExternalSource := TRUE);
    TI.Zone(Z := 20, OrderPos := 20, NextZone := 21, SpeedLimit := 0.04, HoldTicks := 0, ExternalSource := TRUE);
    TI.Zone(Z := 21, OrderPos := 21, NextZone := 22, SpeedLimit := 0.04, HoldTicks := 0, ExternalSource := TRUE);
    TI.Zone(Z := 22, OrderPos := 22, NextZone := 23, SpeedLimit := 0.04, HoldTicks := 0, ExternalSource := TRUE);
    TI.Zone(Z := 23, OrderPos := 23, NextZone := 24, SpeedLimit := 0.04, HoldTicks := 0, ExternalSource := TRUE);
    TI.Zone(Z := 24, OrderPos := 24, NextZone := 25, SpeedLimit := 0.04, HoldTicks := 0, ExternalSource := TRUE);
    TI.Zone(Z := 25, OrderPos := 25, NextZone := 26, SpeedLimit := 0.04, HoldTicks := 0, ExternalSource := TRUE);
    TI.Zone(Z := 26, OrderPos := 26, NextZone := 27, SpeedLimit := 0.04, HoldTicks := 0, ExternalSource := FALSE);
    TI.Zone(Z := 27, OrderPos := 27, NextZone := 28, SpeedLimit := 0.04, HoldTicks := 600, ExternalSource := FALSE);
    TI.Zone(Z := 28, OrderPos := 28, NextZone := 29, SpeedLimit := 0.04, HoldTicks := 600, ExternalSource := FALSE);
    TI.Zone(Z := 29, OrderPos := 29, NextZone := 30, SpeedLimit := 0.04, HoldTicks := 300, ExternalSource := FALSE);
    TI.Zone(Z := 30, OrderPos := 30, NextZone := 31, SpeedLimit := 0.04, HoldTicks := 0, ExternalSource := FALSE);
    TI.Zone(Z := 31, OrderPos := 31, NextZone := 32, SpeedLimit := 0.04, HoldTicks := 0, ExternalSource := FALSE);
    TI.Zone(Z := 32, OrderPos := 32, NextZone := 0, SpeedLimit := 0.04, HoldTicks := 0, ExternalSource := FALSE);
    O.Configure(Count := 16, EntryGood := 1, EntryReject := 9, AnchorM := 0.052, AccelM := 0.1, Scan := 0.05);
    O.Zone(Z := 1, OrderPos := 1, NextZone := 2, SpeedLimit := 0.04, HoldTicks := 0, ExternalSource := FALSE);
    O.Zone(Z := 2, OrderPos := 2, NextZone := 3, SpeedLimit := 0.04, HoldTicks := 0, ExternalSource := FALSE);
    O.Zone(Z := 3, OrderPos := 3, NextZone := 4, SpeedLimit := 0.04, HoldTicks := 0, ExternalSource := FALSE);
    O.Zone(Z := 4, OrderPos := 4, NextZone := 5, SpeedLimit := 0.04, HoldTicks := 0, ExternalSource := FALSE);
    O.Zone(Z := 5, OrderPos := 5, NextZone := 6, SpeedLimit := 0.04, HoldTicks := 0, ExternalSource := FALSE);
    O.Zone(Z := 6, OrderPos := 6, NextZone := 7, SpeedLimit := 0.04, HoldTicks := 0, ExternalSource := FALSE);
    O.Zone(Z := 7, OrderPos := 7, NextZone := 8, SpeedLimit := 0.04, HoldTicks := 0, ExternalSource := FALSE);
    O.Zone(Z := 8, OrderPos := 8, NextZone := 0, SpeedLimit := 0.04, HoldTicks := 0, ExternalSource := FALSE);
    O.Zone(Z := 9, OrderPos := 9, NextZone := 10, SpeedLimit := 0.04, HoldTicks := 0, ExternalSource := FALSE);
    O.Zone(Z := 10, OrderPos := 10, NextZone := 11, SpeedLimit := 0.04, HoldTicks := 0, ExternalSource := FALSE);
    O.Zone(Z := 11, OrderPos := 11, NextZone := 12, SpeedLimit := 0.04, HoldTicks := 0, ExternalSource := FALSE);
    O.Zone(Z := 12, OrderPos := 12, NextZone := 13, SpeedLimit := 0.04, HoldTicks := 0, ExternalSource := FALSE);
    O.Zone(Z := 13, OrderPos := 13, NextZone := 14, SpeedLimit := 0.04, HoldTicks := 0, ExternalSource := FALSE);
    O.Zone(Z := 14, OrderPos := 14, NextZone := 15, SpeedLimit := 0.04, HoldTicks := 0, ExternalSource := FALSE);
    O.Zone(Z := 15, OrderPos := 15, NextZone := 16, SpeedLimit := 0.04, HoldTicks := 0, ExternalSource := FALSE);
    O.Zone(Z := 16, OrderPos := 16, NextZone := 0, SpeedLimit := 0.04, HoldTicks := 0, ExternalSource := FALSE);
    Configured := TRUE;
  END_IF;
  IF Blk < 1 OR Blk > 3 THEN
    Latched := TRUE; ClockFault := 3;
  ELSE
    IF StartedB[Blk] AND Tick <> LastTickB[Blk] + PeriodB[Blk] THEN
      (* A missing or repeated block tick latches the safe state; it is never re-synchronised silently. *)
      Latched := TRUE; ClockFault := 1;
    END_IF;
    StartedB[Blk] := TRUE; LastTickB[Blk] := Tick;
  END_IF;

  (* ---------------- S1 W4: identity gate, before any controller step ----------------
     Block C: an exit (IdExit), the body codes, the outbound high-slot words, every outbound mask bit.
     Block K: the capper body codes. Block S: the boundary bindings (IdBind), the body codes, the inbound high-slot words,
     every inbound mask bit. The zone masks are assembled here (slots 1..32 from the DWORD words, 33..64 from the
     high-slot words). The first failure latches the safe state; lid codes are a separate space and are not gated. *)
  IF NOT Latched AND Blk >= 1 AND Blk <= 3 THEN
    IdF := 0; IdV := 0;
    IF Blk = 1 THEN
      IF VIdExit[1] <> 0 THEN
        M := Ids.SlotOf(C := VIdExit[1]);
        IF M = 0 THEN IdF := 6; IdV := VIdExit[1];
        ELSIF TI.Holds(Item := M) OR O.Holds(Item := M) THEN IdF := 6; IdV := VIdExit[1];
        ELSE
          Ids.Free(Slot := M);
          IF VIdExit[1] = VCTokItem[1] THEN TokLeft := VIdExit[1]; END_IF;
        END_IF;
      END_IF;
      (* M1e-a revision 16: the motion-token item word may keep naming the body of the robot's last motion after that body
         left (TokLeft); any other token clears it, and every other code word is gated as before *)
      IF VCTokItem[1] <> TokLeft THEN TokLeft := 0; END_IF;
      IF IdF = 0 AND NOT Ids.Known(C := VCTokItem[1]) AND (TokLeft = 0 OR VCTokItem[1] <> TokLeft) THEN IdF := 1; IdV := VCTokItem[1]; END_IF;
      IF IdF = 0 AND NOT Ids.Known(C := VCQTag[1]) THEN IdF := 1; IdV := VCQTag[1]; END_IF;
      IF IdF = 0 AND NOT Ids.Known(C := VCBodyTag[1]) THEN IdF := 1; IdV := VCBodyTag[1]; END_IF;
      IF IdF = 0 AND NOT Ids.Known(C := VCEntryTag[1]) THEN IdF := 1; IdV := VCEntryTag[1]; END_IF;
      IF IdF = 0 AND NOT Ids.Known(C := VCEntryTag[2]) THEN IdF := 1; IdV := VCEntryTag[2]; END_IF;
      IF IdF = 0 AND NOT Ids.Known(C := VCPickCand[1]) THEN IdF := 1; IdV := VCPickCand[1]; END_IF;
      IF IdF = 0 AND NOT Ids.Known(C := VCPickCand[2]) THEN IdF := 1; IdV := VCPickCand[2]; END_IF;
      IF IdF = 0 AND NOT Ids.Known(C := VORecItem[1]) THEN IdF := 1; IdV := VORecItem[1]; END_IF;
      FOR Z := 1 TO 16 DO
        HW := INT_TO_WORD(VOHi[Z]); HS := WORD_TO_INT(HW AND WORD#16#7F);
        IF IdF = 0 AND HW <> WORD#0 AND ((HW AND WORD#16#E080) <> WORD#0 OR HS <= 32 OR HS > 64) THEN IdF := 4; IdV := Z; END_IF;
      END_FOR;
      FOR Z := 1 TO 16 DO
        HW := INT_TO_WORD(VOHi[Z]); HS := WORD_TO_INT(HW AND WORD#16#7F); HB := LWORD#0;
        IF HW <> WORD#0 AND HS >= 1 AND HS <= 64 THEN HB := SHL(LWORD#1, HS - 1); END_IF;
        OPresArr[Z] := DWORD_TO_LWORD(VOPres[Z]); IF (HW AND WORD#16#100) <> WORD#0 THEN OPresArr[Z] := OPresArr[Z] OR HB; END_IF;
        OFullyArr[Z] := DWORD_TO_LWORD(VOFully[Z]); IF (HW AND WORD#16#200) <> WORD#0 THEN OFullyArr[Z] := OFullyArr[Z] OR HB; END_IF;
        OApprArr[Z] := DWORD_TO_LWORD(VOAppr[Z]); IF (HW AND WORD#16#400) <> WORD#0 THEN OApprArr[Z] := OApprArr[Z] OR HB; END_IF;
        OSeatArr[Z] := DWORD_TO_LWORD(VOSeat[Z]); IF (HW AND WORD#16#800) <> WORD#0 THEN OSeatArr[Z] := OSeatArr[Z] OR HB; END_IF;
        OStopArr[Z] := DWORD_TO_LWORD(VOStop[Z]); IF (HW AND WORD#16#1000) <> WORD#0 THEN OStopArr[Z] := OStopArr[Z] OR HB; END_IF;
        HM := (OPresArr[Z] OR OFullyArr[Z] OR OApprArr[Z] OR OSeatArr[Z] OR OStopArr[Z] OR HB) AND NOT Ids.Bound;
        IF IdF = 0 AND HM <> LWORD#0 THEN IdF := 5; IdV := FirstItem(M := HM); END_IF;
      END_FOR;
    ELSIF Blk = 2 THEN
      IF IdF = 0 AND NOT Ids.Known(C := VKBody[1]) THEN IdF := 1; IdV := VKBody[1]; END_IF;
      IF IdF = 0 AND NOT Ids.Known(C := VKBody[2]) THEN IdF := 1; IdV := VKBody[2]; END_IF;
    ELSE
      FOR Lane := 1 TO 2 DO
        IF IdF = 0 AND VIdBind[Lane] <> 0 THEN
          M := Ids.Bind(Lane := Lane, C := VIdBind[Lane]);
          IF M < 0 THEN
            IdF := -M; IdV := VIdBind[Lane];
          ELSE
            TI.Retire(Item := M); O.Retire(Item := M);  (* the slot's earlier body's records are retired now *)
          END_IF;
        END_IF;
      END_FOR;
      IF IdF = 0 AND NOT Ids.Known(C := VFItem[1]) THEN IdF := 1; IdV := VFItem[1]; END_IF;
      IF IdF = 0 AND NOT Ids.Known(C := VFItem[2]) THEN IdF := 1; IdV := VFItem[2]; END_IF;
      IF IdF = 0 AND NOT Ids.Known(C := VWBody[1]) THEN IdF := 1; IdV := VWBody[1]; END_IF;
      IF IdF = 0 AND NOT Ids.Known(C := VWBody[2]) THEN IdF := 1; IdV := VWBody[2]; END_IF;
      FOR Z := 1 TO 32 DO
        HW := INT_TO_WORD(VSHi[Z]); HS := WORD_TO_INT(HW AND WORD#16#7F);
        IF IdF = 0 AND HW <> WORD#0 AND ((HW AND WORD#16#E080) <> WORD#0 OR HS <= 32 OR HS > 64) THEN IdF := 4; IdV := Z; END_IF;
      END_FOR;
      FOR Z := 1 TO 32 DO
        HW := INT_TO_WORD(VSHi[Z]); HS := WORD_TO_INT(HW AND WORD#16#7F); HB := LWORD#0;
        IF HW <> WORD#0 AND HS >= 1 AND HS <= 64 THEN HB := SHL(LWORD#1, HS - 1); END_IF;
        SPresArr[Z] := DWORD_TO_LWORD(VSPres[Z]); IF (HW AND WORD#16#100) <> WORD#0 THEN SPresArr[Z] := SPresArr[Z] OR HB; END_IF;
        SFullyArr[Z] := DWORD_TO_LWORD(VSFully[Z]); IF (HW AND WORD#16#200) <> WORD#0 THEN SFullyArr[Z] := SFullyArr[Z] OR HB; END_IF;
        SApprArr[Z] := DWORD_TO_LWORD(VSAppr[Z]); IF (HW AND WORD#16#400) <> WORD#0 THEN SApprArr[Z] := SApprArr[Z] OR HB; END_IF;
        SSeatArr[Z] := DWORD_TO_LWORD(VSSeat[Z]); IF (HW AND WORD#16#800) <> WORD#0 THEN SSeatArr[Z] := SSeatArr[Z] OR HB; END_IF;
        SStopArr[Z] := DWORD_TO_LWORD(VSStop[Z]); IF (HW AND WORD#16#1000) <> WORD#0 THEN SStopArr[Z] := SStopArr[Z] OR HB; END_IF;
        HM := (SPresArr[Z] OR SFullyArr[Z] OR SApprArr[Z] OR SSeatArr[Z] OR SStopArr[Z] OR HB) AND NOT Ids.Bound;
        IF IdF = 0 AND HM <> LWORD#0 THEN IdF := 5; IdV := FirstItem(M := HM); END_IF;
      END_FOR;
    END_IF;
    IF IdF <> 0 THEN Ids.Fail(F := IdF, V := IdV); Latched := TRUE; END_IF;
  END_IF;

  IF Blk = 1 THEN
    (* ---------------- block C: outbound receiving, then the cell ---------------- *)
    (* S1 W5: a planned-stop command is applied once per sequence; a command not valid in the current state is refused *)
    IF NOT Latched AND TRUE AND VPStopSeq[1] <> 0 AND VPStopSeq[1] <> PsAck THEN
      PsAck := VPStopSeq[1];
      IF VPStopCmd[1] = 1 AND PsState = 0 THEN PsState := 1;
      ELSIF VPStopCmd[1] = 2 AND PsState = 2 THEN PsState := 3;
      ELSE PsRefused := PsRefused + 1; END_IF;
    END_IF;
    FOR Z := 1 TO 16 DO
      OEncArr[Z] := LINT_TO_LREAL(VOEnc[Z]) * 9.094947017729282E-13; OBeltArr[Z] := LINT_TO_LREAL(VOBelt[Z]) * 9.094947017729282E-13;
      OAvailArr[Z] := (SHR(INT_TO_WORD(VOAvail[1]), Z - 1) AND WORD#1) <> WORD#0;
    END_FOR;
    FOR Lane := 1 TO 2 DO
      ETagArr[Lane] := Ids.SlotOf(C := VCEntryTag[Lane]);
      ELoadArr[Lane] := LINT_TO_LREAL(VCEntryLoad[Lane]) * 9.094947017729282E-13;
    END_FOR;
    F := INT_TO_WORD(VCFlags[1]);
    EClearArr[1] := (F AND WORD#16#100) <> 0; ERelArr[1] := (F AND WORD#16#200) <> 0; EStopArr[1] := (F AND WORD#16#400) <> 0;
    EClearArr[2] := (F AND WORD#16#800) <> 0; ERelArr[2] := (F AND WORD#16#1000) <> 0; EStopArr[2] := (F AND WORD#16#2000) <> 0;
    (* S0-6P: apply a reconciliation decided in Python on a native witness (the PLC requests, never decides) *)
    IF NOT Latched AND VORecSeq[1] <> 0 AND VORecSeq[1] <> O.RecAck THEN
      Reason := O.Reconcile(Seq := VORecSeq[1], Item := Ids.SlotOf(C := VORecItem[1]), Outcome := VORecOutcome[1], Tick := Tick);
    END_IF;
    (* S1 W1: external boundary collection pause (S2 full-stocks case); an issued request stays issued *)
    IF NOT Latched AND TRUE THEN O.SetPause(On := VOColPause[1] <> 0); END_IF;
    IF NOT Latched THEN
      O.Step(Tick := Tick, Present := OPresArr, Fully := OFullyArr, Approach := OApprArr, Seated := OSeatArr, Stopped := OStopArr,
             Encoder := OEncArr, Belt := OBeltArr, Available := OAvailArr, ETag := ETagArr, ELoad := ELoadArr,
             ERobotClear := EClearArr, EReleased := ERelArr, EStopped := EStopArr);
      (* S1 W4: a body shipped at the boundary frees its slot (M1e-a revision 16: TokLeft if the token names it) *)
      FOR M := 1 TO O.ShipN DO
        IF VCTokItem[1] <> 0 AND Ids.IsBound(Slot := O.ShipSlot[M]) AND Ids.CodeOf(Slot := O.ShipSlot[M]) = VCTokItem[1] THEN
          TokLeft := VCTokItem[1];
        END_IF;
        Ids.Free(Slot := O.ShipSlot[M]);
      END_FOR;
    END_IF;
    (* the R2 image, now from this program's own controllers *)
    NReady := 0;
    FOR Lane := 1 TO 2 DO
      M := VCPickCand[Lane];
      Z := Ids.SlotOf(C := M);
      IF Lane = 1 THEN WReady := M <> 0 AND WA.Claimed(Code := M, Slot := Z); ELSE WReady := M <> 0 AND WB.Claimed(Code := M, Slot := Z); END_IF;
      IF WReady THEN
        NReady := NReady + 1; Ready[NReady] := M;
        IF Lane = 1 THEN Gross[NReady] := WA.ClaimedGross(Code := M, Slot := Z); ELSE Gross[NReady] := WB.ClaimedGross(Code := M, Slot := Z); END_IF;
      END_IF;
    END_FOR;
    FOR M := NReady + 1 TO 4 DO Ready[M] := 0; Gross[M] := 0.0; END_FOR;
    (* S1 W5: no new order while stopping or stopped: the ready list is withheld from the cell *)
    IF NOT Latched AND TRUE THEN
      IF PsState = 1 OR PsState = 2 THEN
        PsHeld := NReady; NReady := 0;
        FOR M := 1 TO 4 DO Ready[M] := 0; Gross[M] := 0.0; END_FOR;
      ELSE
        PsHeld := 0;
      END_IF;
    END_IF;
    NClaimedOut := 0;
    FOR M := 1 TO 4 DO Claimed[M] := 0; END_FOR;
    (* S1 W4: the four newest received deliveries (the same set whenever at most four were received) *)
    FOR M := O.NPending TO 1 BY -1 DO
      IF O.PdReceivedTick[M] >= 0 AND NClaimedOut < 4 THEN NClaimedOut := NClaimedOut + 1; Claimed[NClaimedOut] := Ids.CodeOf(Slot := O.PdItem[M]); END_IF;
    END_FOR;
    GripLoad := LINT_TO_LREAL(VCGripLoad[1]) * 9.094947017729282E-13; QLoad := LINT_TO_LREAL(VCQLoad[1]) * 9.094947017729282E-13;
    BodyX := LINT_TO_LREAL(VCProof[1]) * 9.094947017729282E-13; BodyY := LINT_TO_LREAL(VCProof[2]) * 9.094947017729282E-13;
    BodyZ := LINT_TO_LREAL(VCProof[3]) * 9.094947017729282E-13; BodySpeed := LINT_TO_LREAL(VCProof[4]) * 9.094947017729282E-13;
    Deck := LINT_TO_LREAL(VCProof[5]) * 9.094947017729282E-13; LidRel := LINT_TO_LREAL(VCProof[6]) * 9.094947017729282E-13;
    LidGap := LINT_TO_LREAL(VCProof[7]) * 9.094947017729282E-13; C1 := LINT_TO_LREAL(VCProof[8]) * 9.094947017729282E-13;
    C2 := LINT_TO_LREAL(VCProof[9]) * 9.094947017729282E-13; S1 := LINT_TO_LREAL(VCProof[10]) * 9.094947017729282E-13;
    S2 := LINT_TO_LREAL(VCProof[11]) * 9.094947017729282E-13; Gantry := LINT_TO_LREAL(VCProof[12]) * 9.094947017729282E-13;
    Coarse := LINT_TO_LREAL(VCProof[13]) * 9.094947017729282E-13; Fine := LINT_TO_LREAL(VCProof[14]) * 9.094947017729282E-13;
    FineVel := LINT_TO_LREAL(VCProof[15]) * 9.094947017729282E-13; H1 := LINT_TO_LREAL(VCProof[16]) * 9.094947017729282E-13;
    H2 := LINT_TO_LREAL(VCProof[17]) * 9.094947017729282E-13; Pull := LINT_TO_LREAL(VCProof[18]) * 9.094947017729282E-13;
    LX := LINT_TO_LREAL(VCProof[19]) * 9.094947017729282E-13; LY := LINT_TO_LREAL(VCProof[20]) * 9.094947017729282E-13;
    LZ := LINT_TO_LREAL(VCProof[21]) * 9.094947017729282E-13;
    ELoadG := ELoadArr[1]; ELoadR := ELoadArr[2];
    IBodyTag := INT_TO_UINT(VCBodyTag[1]); ILidTag := INT_TO_UINT(VCLidTag[1]); IScrap := INT_TO_UINT(VCScrap[1]);
    ITokKind := INT_TO_UINT(VCTokKind[1]); ITokState := INT_TO_UINT(VCTokState[1]); ITokItem := INT_TO_UINT(VCTokItem[1]);
    IQTag := INT_TO_UINT(VCQTag[1]); IEntryTagG := INT_TO_UINT(VCEntryTag[1]); IEntryTagR := INT_TO_UINT(VCEntryTag[2]);
    INOut := INT_TO_UINT(OutRpN); IOutSeq := INT_TO_UINT(OutRpSeq); IOutAccepted := INT_TO_UINT(OutRpAcc);
    IOutReason := INT_TO_UINT(OutRpReason); IOutEpoch := INT_TO_UINT(OutRpN);
    INIn := INT_TO_UINT(InRpN); IInSeq := INT_TO_UINT(InRpSeq); IInAccepted := INT_TO_UINT(InRpAcc); IInReason := INT_TO_UINT(InRpReason);
    OutRpN := 0; InRpN := 0;
    InSeq := 0; InOp := 0; InItem := 0; InLane := 0; InJob := 0; OutSeq := 0; OutOp := 0; OutItem := 0; OutRoute := 0;
    OutGross := 0.0;
    IF NOT Latched THEN
    (* cell_control.fixture_is_parked *)
    IF H1 >= H2 THEN HMax := H1; ELSE HMax := H2; END_IF;
    IF S1 >= S2 THEN SMax := S1; ELSE SMax := S2; END_IF;
    Parked := ABS(Gantry) < 0.001 AND ABS(Coarse) < 0.001 AND ABS(Fine) < 0.0002
              AND HMax < 0.001 AND SMax < 0.001;
    (* driver glue: a fresh proof controller for the next order *)
    IF ResetNeeded AND IBodyTag = 0 AND Parked AND P.State = 13 THEN
      P.Reset(); ProofResets := ProofResets + 1;
    END_IF;
    (* driver glue: the proof request uses the cell state before this scan's cell step *)
    ProofReq := 0;
    IF CellFault = 0 AND Mode = 1 AND L.State = 15 THEN ProofReq := L.Item; END_IF;
    P.Step(Tick := Tick, Request := ProofReq, ReportedGross := L.Mass, HasReported := L.HasMass,
           BodyTag := UINT_TO_INT(IBodyTag), LidTag := UINT_TO_INT(ILidTag), RobotClear := (F AND WORD#16#40) <> 0,
           BodyX := BodyX, BodyY := BodyY, BodyZ := BodyZ, BodySpeed := BodySpeed, DeckLoad := Deck, LidRelZ := LidRel, LidGap := LidGap,
           Contact1 := C1, Contact2 := C2, Stroke1 := S1, Stroke2 := S2, GantryY := Gantry, CoarseZ := Coarse,
           FineZ := Fine, FineVel := FineVel, Hook1 := H1, Hook2 := H2, LidPull := Pull,
           ScrapCount := UINT_TO_INT(IScrap), LidPresent := (F AND WORD#16#80) <> 0, LX := LX, LY := LY, LZ := LZ);
    (* driver glue: the outbound receiver claim of the current unloading job *)
    Claim := 0;
    IF UnloadExists THEN
      FOR K := 1 TO 4 DO
        IF Claimed[K] <> 0 AND Claimed[K] = U.Item THEN Claim := U.Item; END_IF;
      END_FOR;
    END_IF;
    (* declared timing: an inbound-transport denial faults the cell one scan later, before the cell step *)
    IF INIn = 1 AND IInAccepted = 0 AND CellFault = 0 THEN
      CellFault := 4; CellFaultState := 0; CellFaultReason := UINT_TO_INT(IInReason);
    END_IF;

    (* CellControl.step *)
    Hold := FALSE;
    IF CellFault <> 0 OR Mode = 3 THEN
      Hold := TRUE;
    ELSE
      IF Mode = 1 THEN
        IF ResetNeeded THEN
          IF P.State <> 1 THEN Hold := TRUE; ELSE ResetNeeded := FALSE; END_IF;
        END_IF;
        IF NOT Hold THEN
          IF L.State = 2 THEN
            (* CellControl._select *)
            FOR K := 1 TO NReady DO
              Idx := (Ready[K] / 1000 - 1) * 1000 + (Ready[K] MOD 1000) - 1;
              IF NOT FirstReadySet[Idx] THEN FirstReadySet[Idx] := TRUE; FirstReady[Idx] := Tick; END_IF;
            END_FOR;
            Preferred := 0; Candidates := 0;
            FOR K := 1 TO NReady DO
              InCompleted := FALSE;
              FOR J := 1 TO MIN(NCompleted, 4) DO  (* S1 W4: the ring *)
                IF Completed[J] = Ready[K] THEN InCompleted := TRUE; END_IF;
              END_FOR;
              IF NOT InCompleted THEN
                Candidates := Candidates + 1;
                IF Ready[K] / 1000 = NextLane THEN Preferred := Preferred + 1; END_IF;
              END_IF;
            END_FOR;
            Best := 0;
            FOR K := 1 TO NReady DO
              InCompleted := FALSE;
              FOR J := 1 TO MIN(NCompleted, 4) DO  (* S1 W4: the ring *)
                IF Completed[J] = Ready[K] THEN InCompleted := TRUE; END_IF;
              END_FOR;
              Use := NOT InCompleted AND (Preferred = 0 OR Ready[K] / 1000 = NextLane);
              IF Use THEN
                IF Best = 0 THEN
                  Best := K;
                ELSE
                  Idx := (Ready[K] / 1000 - 1) * 1000 + (Ready[K] MOD 1000) - 1;
                  J := (Ready[Best] / 1000 - 1) * 1000 + (Ready[Best] MOD 1000) - 1;
                  IF FirstReady[Idx] < FirstReady[J] OR (FirstReady[Idx] = FirstReady[J] AND Ready[K] < Ready[Best]) THEN
                    Best := K;
                  END_IF;
                END_IF;
              END_IF;
            END_FOR;
            IF Best <> 0 THEN L.SetTarget(Code := Ready[Best]); END_IF;
          END_IF;
          L.Step(Tick := Tick, TokKind := UINT_TO_INT(ITokKind), TokState := UINT_TO_INT(ITokState),
                 TokItem := UINT_TO_INT(ITokItem), MotionDone := (F AND WORD#16#1) <> 0,
                 JawsClosed := (F AND WORD#16#2) <> 0, JawsOpen := (F AND WORD#16#4) <> 0,
                 SourceClear := (F AND WORD#16#8) <> 0, QReady := (F AND WORD#16#10) <> 0,
                 QStopped := (F AND WORD#16#20) <> 0, GripLoad := GripLoad, QLoad := QLoad,
                 QTag := UINT_TO_INT(IQTag), NReady := NReady, ReadyCode := Ready, ReadyGross := Gross);
          InSeq := L.MsgSeq; InOp := L.MsgOp; InItem := L.MsgItem; InLane := L.MsgLane; InJob := L.MsgJob;
          CState := L.State; CItem := L.Item; CLane := L.Lane; CRoute := 0; CMotion := L.CMotion;
          CTokKind := 1; CTokState := L.State; CTokItem := L.Item; CGrip := L.CGrip;
          CFCode := L.FaultCode; CFState := L.FaultState; CFReason := 0;
          IF L.State = 15 AND P.State = 13 AND Parked THEN
            IF P.Item <> L.Item THEN
              CellFault := 2; Hold := TRUE;
            ELSE
              Route := 0;
              IF P.Verdict = 1 THEN Route := 1; ELSIF P.Verdict = 2 THEN Route := 2; END_IF;
              IF Route = 0 THEN
                CellFault := 3; Hold := TRUE;
              ELSE
                U.Start(NewItem := L.Item, NewLane := L.Lane, NewRoute := Route, NewMass := L.Mass,
                        SequenceStart := NextSequence, Tick := Tick);
                UnloadExists := TRUE;
                Mode := 2;
              END_IF;
            END_IF;
          END_IF;
        END_IF;
      END_IF;
      IF NOT Hold AND Mode = 2 THEN
        IF U.Route = 1 THEN
          U.Step(Tick := Tick, TokKind := UINT_TO_INT(ITokKind), TokState := UINT_TO_INT(ITokState),
                 TokItem := UINT_TO_INT(ITokItem), MotionDone := (F AND WORD#16#1) <> 0,
                 JawsClosed := (F AND WORD#16#2) <> 0, JawsOpen := (F AND WORD#16#4) <> 0, GripLoad := GripLoad,
                 QLoad := QLoad, QTag := UINT_TO_INT(IQTag), ETag := UINT_TO_INT(IEntryTagG), ELoad := ELoadG,
                 ERobotClear := (F AND WORD#16#100) <> 0, EReleased := (F AND WORD#16#200) <> 0,
                 EStopped := (F AND WORD#16#400) <> 0, FixtureClear := Parked, ClaimedItem := Claim,
                 NReplies := UINT_TO_INT(INOut), ReplySeq := UINT_TO_INT(IOutSeq), ReplyEpoch := UINT_TO_INT(IOutEpoch),
                 ReplyReason := UINT_TO_INT(IOutReason), ReplyAccepted := IOutAccepted <> 0);
        ELSE
          U.Step(Tick := Tick, TokKind := UINT_TO_INT(ITokKind), TokState := UINT_TO_INT(ITokState),
                 TokItem := UINT_TO_INT(ITokItem), MotionDone := (F AND WORD#16#1) <> 0,
                 JawsClosed := (F AND WORD#16#2) <> 0, JawsOpen := (F AND WORD#16#4) <> 0, GripLoad := GripLoad,
                 QLoad := QLoad, QTag := UINT_TO_INT(IQTag), ETag := UINT_TO_INT(IEntryTagR), ELoad := ELoadR,
                 ERobotClear := (F AND WORD#16#800) <> 0, EReleased := (F AND WORD#16#1000) <> 0,
                 EStopped := (F AND WORD#16#2000) <> 0, FixtureClear := Parked, ClaimedItem := Claim,
                 NReplies := UINT_TO_INT(INOut), ReplySeq := UINT_TO_INT(IOutSeq), ReplyEpoch := UINT_TO_INT(IOutEpoch),
                 ReplyReason := UINT_TO_INT(IOutReason), ReplyAccepted := IOutAccepted <> 0);
        END_IF;
        OutSeq := U.MsgSeq; OutOp := U.MsgOp;
        IF OutSeq <> 0 THEN OutItem := U.Item; OutRoute := U.Route; OutGross := U.Mass; END_IF;
        CState := U.State; CItem := U.Item; CLane := U.Lane; CRoute := U.Route; CMotion := U.CMotion;
        CTokKind := 2; CTokState := U.State; CTokItem := U.Item; CGrip := U.CGrip;
        CFCode := U.FaultCode; CFState := U.FaultState; CFReason := U.FaultReason;
        IF U.State = 33 THEN
          NCompleted := NCompleted + 1; Completed[(NCompleted - 1) MOD 4 + 1] := U.Item;  (* S1 W4: ring of 4 *)
          NextSequence := U.Seq;
          IF U.Lane = 1 THEN NextLane := 2; ELSE NextLane := 1; END_IF;
          IF 2 > 0 AND NCompleted >= 2 THEN  (* S1 W4: order count 0 = unbounded *)
            Mode := 3;
          ELSE
            L.NextJob(Tick := Tick);
            Mode := 1; ResetNeeded := TRUE;
          END_IF;
        END_IF;
      END_IF;
    END_IF;
    IF Hold THEN
      (* CellControl._hold_command *)
      IF CellFault <> 0 THEN CState := 16;
      ELSIF Mode = 3 THEN CState := 35;
      ELSIF Mode = 2 THEN CState := U.State;
      ELSE CState := L.State; END_IF;
      CItem := L.Item; CLane := L.Lane; CRoute := 0; CMotion := 0; CTokKind := 3; CTokState := 0; CTokItem := 0; CGrip := 1;
      IF CellFault <> 0 THEN CFCode := CellFault; CFState := CellFaultState; CFReason := CellFaultReason;
      ELSIF Mode = 2 THEN CFCode := U.FaultCode; CFState := U.FaultState; CFReason := U.FaultReason;
      ELSE CFCode := L.FaultCode; CFState := L.FaultState; CFReason := 0; END_IF;
    END_IF;
    (* the cell's messages reach this program's own endpoints at once, as in the driver; replies go to the next scan *)
    (* S1 W4: the endpoints take slots; a message about an unbound body is an identity fault *)
    IdMsgOk := TRUE;
    IF InSeq <> 0 THEN
      IF Ids.SlotOf(C := InItem) = 0 THEN Ids.Fail(F := 1, V := InItem); IdMsgOk := FALSE; END_IF;
    END_IF;
    IF IdMsgOk AND OutSeq <> 0 THEN
      IF Ids.SlotOf(C := OutItem) = 0 THEN Ids.Fail(F := 1, V := OutItem); IdMsgOk := FALSE; END_IF;
    END_IF;
    IF NOT IdMsgOk THEN Latched := TRUE; END_IF;
    IF IdMsgOk AND InSeq <> 0 THEN
      Reason := TI.ExternalMessage(Seq := InSeq, Op := InOp, Job := InJob, Item := Ids.SlotOf(C := InItem),
                                   Source := 16 + (InLane - 1) * (32 - 16), Tick := Tick);
      InRpN := 1; InRpSeq := InSeq; InRpAcc := BOOL_TO_INT(Reason = 0); InRpReason := Reason;
    END_IF;
    IF IdMsgOk AND OutSeq <> 0 THEN
      Reason := O.Message(Seq := OutSeq, Op := OutOp, Item := Ids.SlotOf(C := OutItem), Route := OutRoute, PayloadTick := Tick, Gross := OutGross);
      OutRpN := 1; OutRpSeq := OutSeq; OutRpAcc := BOOL_TO_INT(Reason = 0); OutRpReason := Reason;
    END_IF;
    END_IF;
  IF Latched THEN
    (* safe state: the robot holds its pose and grip (a command with a fault), the fixture holds every axis *)
    CMotion := 0; CTokKind := 3; CTokState := 0; CTokItem := 0; CGrip := 1; CFCode := 7; CFState := 0; CFReason := 0;
    InSeq := 0; OutSeq := 0;
    SafeLatched := 1;
  END_IF;

  (* Output image. *)
  QMode := INT_TO_UINT(Mode); QCmdState := INT_TO_UINT(CState); QCmdItem := INT_TO_UINT(CItem);
  QCmdLane := INT_TO_UINT(CLane); QCmdRoute := INT_TO_UINT(CRoute); QCmdMotion := INT_TO_UINT(CMotion);
  QTokKind := INT_TO_UINT(CTokKind); QTokState := INT_TO_UINT(CTokState); QTokItem := INT_TO_UINT(CTokItem);
  QGrip := INT_TO_UINT(CGrip); QFaultCode := INT_TO_UINT(CFCode); QFaultState := INT_TO_UINT(CFState);
  QFaultReason := INT_TO_UINT(CFReason);
  QProofBits := BOOL_TO_UINT(P.CClamp) + 2 * BOOL_TO_UINT(P.CDock) + 4 * BOOL_TO_UINT(P.CLower)
                + 8 * BOOL_TO_UINT(P.CHooks) + 16 * BOOL_TO_UINT(P.CHoldAll OR Latched) + 32 * BOOL_TO_UINT(P.CCoarseTarget);
  IF Latched THEN QFine := 4; ELSE QFine := INT_TO_UINT(P.CFine); END_IF;
  QProofState := INT_TO_UINT(P.State);
  QInSeq := INT_TO_UINT(InSeq); QInOp := INT_TO_UINT(InOp); QInItem := INT_TO_UINT(InItem);
  QInLane := INT_TO_UINT(InLane); QInJob := INT_TO_UINT(InJob);
  QOutSeq := INT_TO_UINT(OutSeq); QOutOp := INT_TO_UINT(OutOp); QOutItem := INT_TO_UINT(OutItem);
  QOutRoute := INT_TO_UINT(OutRoute);
  QLoadState := INT_TO_UINT(L.State); QLoadItem := INT_TO_UINT(L.Item); QLoadLane := INT_TO_UINT(L.Lane);
  QJobs := INT_TO_UINT(L.Jobs); QLoadSeq := INT_TO_UINT(L.Seq); QQActive := BOOL_TO_UINT(L.QActive);
  QTarget := INT_TO_UINT(L.Target); QNextLane := INT_TO_UINT(NextLane); QResetNeeded := BOOL_TO_UINT(ResetNeeded);
  QNCompleted := INT_TO_UINT(NCompleted);
  QCompleted1 := INT_TO_UINT(Completed[1]); QCompleted2 := INT_TO_UINT(Completed[2]);
  QCompleted3 := INT_TO_UINT(Completed[3]); QCompleted4 := INT_TO_UINT(Completed[4]);
  QNextSequence := INT_TO_UINT(NextSequence);
  IF UnloadExists THEN
    QUnloadState := INT_TO_UINT(U.State); QUnloadItem := INT_TO_UINT(U.Item); QUnloadRoute := INT_TO_UINT(U.Route);
    QUnloadSeq := INT_TO_UINT(U.Seq); QAwaitSeq := INT_TO_UINT(U.AwaitSeq); QAwaitOp := INT_TO_UINT(U.AwaitOp);
    QUnloadOwner := INT_TO_UINT(U.Owner); QUnloadStateSince := U.StateSince; QUnloadStableSince := U.StableSince;
  ELSE
    QUnloadState := 0; QUnloadItem := 0; QUnloadRoute := 0; QUnloadSeq := 0; QAwaitSeq := 0; QAwaitOp := 0;
    QUnloadOwner := 0; QUnloadStateSince := 0; QUnloadStableSince := -1;
  END_IF;
  QProofItem := INT_TO_UINT(P.Item); QProofLid := INT_TO_UINT(P.Lid); QVerdict := INT_TO_UINT(P.Verdict);
  QProofReason := INT_TO_UINT(P.Reason); QHoldSamples := INT_TO_UINT(P.HoldSamples);
  QScrapReserved := BOOL_TO_UINT(P.ScrapReserved); QScrapBefore := INT_TO_UINT(P.ScrapBefore + 1);
  QProofResets := INT_TO_UINT(ProofResets);
  QCellFaultCode := INT_TO_UINT(CellFault); QCellFaultState := INT_TO_UINT(CellFaultState);
  QCellFaultReason := INT_TO_UINT(CellFaultReason); QLoadFaultCode := INT_TO_UINT(L.FaultCode);
  QLoadFaultState := INT_TO_LINT(L.FaultState); QLoadFaultReason := 0;
  QGantryTarget := LREAL_TO_LINT(P.DockTarget * 1099511627776.0);
  QPullTarget := LREAL_TO_LINT(P.CPull * 1099511627776.0);
  QOutGross := LREAL_TO_LINT(OutGross * 1099511627776.0);
  IF L.HasMass THEN QLoadMass := LREAL_TO_LINT(L.Mass * 1099511627776.0); ELSE QLoadMass := 0; END_IF;
  IF P.HasGross THEN QProofGross := LREAL_TO_LINT(P.Gross * 1099511627776.0); ELSE QProofGross := 0; END_IF;
  IF P.HoldSamples > 0 THEN
    QForceMin := LREAL_TO_LINT(P.ForceMin * 1099511627776.0); QForceMax := LREAL_TO_LINT(P.ForceMax * 1099511627776.0);
  ELSE
    QForceMin := 0; QForceMax := 0;
  END_IF;
  QMaxRel := LREAL_TO_LINT(P.MaxRel * 1099511627776.0);
  QQualifiedSince := P.QualifiedSince; QProofSince := P.ProofSince; QLoadStateSince := L.StateSince;
  QProofStateSince := P.StateSince; QLoadSince := L.Since; QProofStableSince := P.StableSince; QScrapSince := P.ScrapSince;
  IF P.HasBase THEN
    QBaseLid := LREAL_TO_LINT(P.BaseLid * 1099511627776.0); QBaseX := LREAL_TO_LINT(P.BaseX * 1099511627776.0);
    QBaseY := LREAL_TO_LINT(P.BaseY * 1099511627776.0); QBaseZ := LREAL_TO_LINT(P.BaseZ * 1099511627776.0);
  ELSE
    QBaseLid := 0; QBaseX := 0; QBaseY := 0; QBaseZ := 0;
  END_IF;
  CellQ_1 := QMode;
  CellQ_2 := QCmdState;
  CellQ_3 := QCmdItem;
  CellQ_4 := QCmdLane;
  CellQ_5 := QCmdRoute;
  CellQ_6 := QCmdMotion;
  CellQ_7 := QTokKind;
  CellQ_8 := QTokState;
  CellQ_9 := QTokItem;
  CellQ_10 := QGrip;
  CellQ_11 := QFaultCode;
  CellQ_12 := QFaultState;
  CellQ_13 := QFaultReason;
  CellQ_14 := QProofBits;
  CellQ_15 := QFine;
  CellQ_16 := QProofState;
  CellQ_17 := 0;
  CellQ_18 := QInSeq;
  CellQ_19 := QInOp;
  CellQ_20 := QInItem;
  CellQ_21 := QInLane;
  CellQ_22 := QInJob;
  CellQ_23 := QOutSeq;
  CellQ_24 := QOutOp;
  CellQ_25 := QOutItem;
  CellQ_26 := QOutRoute;
  CellQ_27 := 0;
  CellQ_28 := QLoadState;
  CellQ_29 := QLoadItem;
  CellQ_30 := QLoadLane;
  CellQ_31 := QJobs;
  CellQ_32 := QLoadSeq;
  CellQ_33 := QQActive;
  CellQ_34 := QTarget;
  CellQ_35 := QNextLane;
  CellQ_36 := QResetNeeded;
  CellQ_37 := QNCompleted;
  CellQ_38 := QCompleted1;
  CellQ_39 := QCompleted2;
  CellQ_40 := QCompleted3;
  CellQ_41 := QCompleted4;
  CellQ_42 := QNextSequence;
  CellQ_43 := QUnloadState;
  CellQ_44 := QUnloadItem;
  CellQ_45 := QUnloadRoute;
  CellQ_46 := QUnloadSeq;
  CellQ_47 := QAwaitSeq;
  CellQ_48 := QAwaitOp;
  CellQ_49 := QUnloadOwner;
  CellQ_50 := QProofItem;
  CellQ_51 := QProofLid;
  CellQ_52 := QVerdict;
  CellQ_53 := QProofReason;
  CellQ_54 := QHoldSamples;
  CellQ_55 := QScrapReserved;
  CellQ_56 := QScrapBefore;
  CellQ_57 := QProofResets;
  CellQ_58 := QCellFaultCode;
  CellQ_59 := QCellFaultState;
  CellQ_60 := QCellFaultReason;
  CellQ_61 := QLoadFaultCode;
  CellL_1 := QGantryTarget;
  CellL_2 := QPullTarget;
  CellL_3 := QOutGross;
  CellL_4 := QLoadMass;
  CellL_5 := QProofGross;
  CellL_6 := QForceMin;
  CellL_7 := QForceMax;
  CellL_8 := QMaxRel;
  CellL_9 := QQualifiedSince;
  CellL_10 := QProofSince;
  CellL_11 := QLoadStateSince;
  CellL_12 := QUnloadStateSince;
  CellL_13 := QProofStateSince;
  CellL_14 := QLoadSince;
  CellL_15 := QUnloadStableSince;
  CellL_16 := QProofStableSince;
  CellL_17 := QScrapSince;
  CellL_18 := QBaseLid;
  CellL_19 := QBaseX;
  CellL_20 := QBaseY;
  CellL_21 := QBaseZ;
  CellL_22 := QLoadFaultState;
  CellL_23 := QLoadFaultReason;
    (* S1 W5: in-flight mask, then the stop/resume transitions *)
    IF NOT Latched AND TRUE THEN
      PsMask := 0;
      IF TI.NActive > 0 THEN PsMask := PsMask + 1; END_IF;
      IF O.T.NActive > 0 THEN PsMask := PsMask + 2; END_IF;
      IF CapA.State <> 1 AND CapA.State <> 15 THEN PsMask := PsMask + 4; END_IF;
      IF CapB.State <> 1 AND CapB.State <> 15 THEN PsMask := PsMask + 8; END_IF;
      IF FA.State <> 1 AND FA.State <> 4 AND FA.State <> 8 THEN PsMask := PsMask + 16; END_IF;
      IF FB.State <> 1 AND FB.State <> 4 AND FB.State <> 8 THEN PsMask := PsMask + 32; END_IF;
      IF WA.Item <> 0 AND NOT WA.Permit THEN PsMask := PsMask + 64; END_IF;
      IF WB.Item <> 0 AND NOT WB.Permit THEN PsMask := PsMask + 128; END_IF;
      IF CellFault <> 0 OR ((Mode <> 1 OR L.State <> 2 OR ResetNeeded) AND Mode <> 3) THEN PsMask := PsMask + 256; END_IF;
      IF PsState = 1 AND PsMask = 0 AND PStopWetHeld THEN PsState := 2;
      ELSIF PsState = 3 AND PStopWetFree THEN PsState := 0; END_IF;
    END_IF;

  ELSIF Blk = 2 AND NOT Latched THEN
    (* ---------------- block K: cappers, with the exit-beam tag hold ---------------- *)
    KB := VKBits[1]; BodyIn := VKBody[1]; PresentIn := (KB AND DWORD#1) <> DWORD#0;
    IF CapA.State = 15 AND VKExit[1] <> 0 THEN BodyIn := CapA.Body; PresentIn := TRUE; END_IF;
    CapA.Step(Tick := Tick, BodyId := BodyIn, BodyPresent := PresentIn, Indexed := (KB AND DWORD#2) <> DWORD#0,
      Stopped := (KB AND DWORD#4) <> DWORD#0, GuidesClosed := (KB AND DWORD#8) <> DWORD#0, GuidesOpen := (KB AND DWORD#16) <> DWORD#0,
      BodyStopUp := (KB AND DWORD#32) <> DWORD#0, BodyStopDown := (KB AND DWORD#64) <> DWORD#0, SourceLidId := VKSrcLid[1],
      SourceReady := (KB AND DWORD#128) <> DWORD#0, SourceStopUp := (KB AND DWORD#256) <> DWORD#0, SourceStopDown := (KB AND DWORD#512) <> DWORD#0,
      PusherHome := (KB AND DWORD#1024) <> DWORD#0, PusherFeed := (KB AND DWORD#2048) <> DWORD#0, PusherRelieved := (KB AND DWORD#4096) <> DWORD#0,
      PusherUp := (KB AND DWORD#8192) <> DWORD#0, PusherDown := (KB AND DWORD#16384) <> DWORD#0, FingersIn := (KB AND DWORD#32768) <> DWORD#0,
      FingersOut := (KB AND DWORD#65536) <> DWORD#0, HeadUp := (KB AND DWORD#131072) <> DWORD#0, HeadDown := (KB AND DWORD#262144) <> DWORD#0,
      LidId := VKLid[1], LidAtNest := (KB AND DWORD#524288) <> DWORD#0, LidSeated := (KB AND DWORD#1048576) <> DWORD#0,
      PressForce := LINT_TO_LREAL(VKPress[1]) * 9.094947017729282E-13);
    CapImgReady[1] := (KB AND DWORD#131072) <> DWORD#0 AND (KB AND DWORD#32) <> DWORD#0 AND (KB AND DWORD#8192) <> DWORD#0
                      AND (KB AND DWORD#1024) <> DWORD#0 AND (KB AND DWORD#32768) <> DWORD#0 AND (KB AND DWORD#128) <> DWORD#0;
    KB := VKBits[2]; BodyIn := VKBody[2]; PresentIn := (KB AND DWORD#1) <> DWORD#0;
    IF CapB.State = 15 AND VKExit[2] <> 0 THEN BodyIn := CapB.Body; PresentIn := TRUE; END_IF;
    CapB.Step(Tick := Tick, BodyId := BodyIn, BodyPresent := PresentIn, Indexed := (KB AND DWORD#2) <> DWORD#0,
      Stopped := (KB AND DWORD#4) <> DWORD#0, GuidesClosed := (KB AND DWORD#8) <> DWORD#0, GuidesOpen := (KB AND DWORD#16) <> DWORD#0,
      BodyStopUp := (KB AND DWORD#32) <> DWORD#0, BodyStopDown := (KB AND DWORD#64) <> DWORD#0, SourceLidId := VKSrcLid[2],
      SourceReady := (KB AND DWORD#128) <> DWORD#0, SourceStopUp := (KB AND DWORD#256) <> DWORD#0, SourceStopDown := (KB AND DWORD#512) <> DWORD#0,
      PusherHome := (KB AND DWORD#1024) <> DWORD#0, PusherFeed := (KB AND DWORD#2048) <> DWORD#0, PusherRelieved := (KB AND DWORD#4096) <> DWORD#0,
      PusherUp := (KB AND DWORD#8192) <> DWORD#0, PusherDown := (KB AND DWORD#16384) <> DWORD#0, FingersIn := (KB AND DWORD#32768) <> DWORD#0,
      FingersOut := (KB AND DWORD#65536) <> DWORD#0, HeadUp := (KB AND DWORD#131072) <> DWORD#0, HeadDown := (KB AND DWORD#262144) <> DWORD#0,
      LidId := VKLid[2], LidAtNest := (KB AND DWORD#524288) <> DWORD#0, LidSeated := (KB AND DWORD#1048576) <> DWORD#0,
      PressForce := LINT_TO_LREAL(VKPress[2]) * 9.094947017729282E-13);
    CapImgReady[2] := (KB AND DWORD#131072) <> DWORD#0 AND (KB AND DWORD#32) <> DWORD#0 AND (KB AND DWORD#8192) <> DWORD#0
                      AND (KB AND DWORD#1024) <> DWORD#0 AND (KB AND DWORD#32768) <> DWORD#0 AND (KB AND DWORD#128) <> DWORD#0;

  ELSIF Blk = 3 AND NOT Latched THEN
    (* ---------------- block S: availability glue, weighers, fillers, inbound transport ---------------- *)
    FOR Z := 1 TO 32 DO
      SEncArr[Z] := LINT_TO_LREAL(VSEnc[Z]) * 9.094947017729282E-13; SBeltArr[Z] := LINT_TO_LREAL(VSBelt[Z]) * 9.094947017729282E-13;
      SAvailArr[Z] := (SHR(VSAvail[1], Z - 1) AND DWORD#1) <> DWORD#0; SPermit[Z] := TRUE;
    END_FOR;
    (* lane A *)
    SPermit[12] := CapA.CDeparture;
    SAvailArr[12] := CapA.State = 1 AND CapImgReady[1];
    WA.Step(Tick := Tick, BodyId := VWBody[1], BodySlot := Ids.SlotOf(C := VWBody[1]), Indexed := (INT_TO_WORD(VWBits[1]) AND WORD#1) <> 0,
            Stopped := (INT_TO_WORD(VWBits[1]) AND WORD#2) <> 0, GrossKg := LINT_TO_LREAL(VWGross[1]) * 9.094947017729282E-13,
            LidPresent := (INT_TO_WORD(VWBits[1]) AND WORD#4) <> 0);
    SPermit[13] := WA.Permit;
    SAvailArr[16] := (INT_TO_WORD(VPickClear[1]) AND WORD#1) <> 0;
    (* lane B *)
    SPermit[28] := CapB.CDeparture;
    SAvailArr[28] := CapB.State = 1 AND CapImgReady[2];
    WB.Step(Tick := Tick, BodyId := VWBody[2], BodySlot := Ids.SlotOf(C := VWBody[2]), Indexed := (INT_TO_WORD(VWBits[2]) AND WORD#1) <> 0,
            Stopped := (INT_TO_WORD(VWBits[2]) AND WORD#2) <> 0, GrossKg := LINT_TO_LREAL(VWGross[2]) * 9.094947017729282E-13,
            LidPresent := (INT_TO_WORD(VWBits[2]) AND WORD#4) <> 0);
    SPermit[29] := WB.Permit;
    SAvailArr[32] := (INT_TO_WORD(VPickClear[1]) AND WORD#2) <> 0;
    FA.Step(Tick := Tick, ItemId := VFItem[1], Indexed := (INT_TO_WORD(VFBits[1]) AND WORD#1) <> 0,
            Stopped := (INT_TO_WORD(VFBits[1]) AND WORD#2) <> 0, ClampClosed := (INT_TO_WORD(VFBits[1]) AND WORD#4) <> 0,
            ClampOpen := (INT_TO_WORD(VFBits[1]) AND WORD#8) <> 0, NozzleDown := (INT_TO_WORD(VFBits[1]) AND WORD#16) <> 0,
            NozzleUp := (INT_TO_WORD(VFBits[1]) AND WORD#32) <> 0, LoadKg := LINT_TO_LREAL(VFLoad[1]) * 9.094947017729282E-13,
            NozzleFlow := LINT_TO_LREAL(VFFlow[1]) * 9.094947017729282E-13, ValvePosition := LINT_TO_LREAL(VFValve[1]) * 9.094947017729282E-13);
    SPermit[11] := FA.CDeparture;
    IF C_Allow THEN
    FB.Step(Tick := Tick, ItemId := VFItem[2], Indexed := (INT_TO_WORD(VFBits[2]) AND WORD#1) <> 0,
            Stopped := (INT_TO_WORD(VFBits[2]) AND WORD#2) <> 0, ClampClosed := (INT_TO_WORD(VFBits[2]) AND WORD#4) <> 0,
            ClampOpen := (INT_TO_WORD(VFBits[2]) AND WORD#8) <> 0, NozzleDown := (INT_TO_WORD(VFBits[2]) AND WORD#16) <> 0,
            NozzleUp := (INT_TO_WORD(VFBits[2]) AND WORD#32) <> 0, LoadKg := LINT_TO_LREAL(VFLoad[2]) * 9.094947017729282E-13,
            NozzleFlow := LINT_TO_LREAL(VFFlow[2]) * 9.094947017729282E-13, ValvePosition := LINT_TO_LREAL(VFValve[2]) * 9.094947017729282E-13);
    END_IF;
    IF NOT C_Allow THEN
      SPermit[25] := FALSE; SPermit[26] := FALSE; SAvailArr[27] := FALSE;
    END_IF;
    SPermit[27] := C_Allow AND FB.CDeparture;
    (* S1 W5: no order leaves the boundary zones while stopping; the inbound line is frozen while stopped *)
    IF TRUE THEN
      IF PsState = 1 THEN
        SPermit[9] := FALSE; SPermit[25] := FALSE;
      ELSIF PsState = 2 THEN
        FOR Z := 1 TO 32 DO SPermit[Z] := FALSE; END_FOR;
      END_IF;
    END_IF;
    TI.Step(Tick := Tick, Present := SPresArr, Fully := SFullyArr, Approach := SApprArr, Seated := SSeatArr, Stopped := SStopArr,
            Encoder := SEncArr, Belt := SBeltArr, Available := SAvailArr, Permit := SPermit);
  END_IF;
  IF Latched THEN SafeLatched := 1; END_IF;

  ORState_1 := INT_TO_UINT(O.RState[1]); OLoc_1 := INT_TO_UINT(O.T.LocZone[1]); SLoc_1 := INT_TO_UINT(TI.LocZone[1]);
  ORState_2 := INT_TO_UINT(O.RState[2]); OLoc_2 := INT_TO_UINT(O.T.LocZone[2]); SLoc_2 := INT_TO_UINT(TI.LocZone[2]);
  ORState_3 := INT_TO_UINT(O.RState[3]); OLoc_3 := INT_TO_UINT(O.T.LocZone[3]); SLoc_3 := INT_TO_UINT(TI.LocZone[3]);
  ORState_4 := INT_TO_UINT(O.RState[4]); OLoc_4 := INT_TO_UINT(O.T.LocZone[4]); SLoc_4 := INT_TO_UINT(TI.LocZone[4]);
  ORState_5 := INT_TO_UINT(O.RState[5]); OLoc_5 := INT_TO_UINT(O.T.LocZone[5]); SLoc_5 := INT_TO_UINT(TI.LocZone[5]);
  ORState_6 := INT_TO_UINT(O.RState[6]); OLoc_6 := INT_TO_UINT(O.T.LocZone[6]); SLoc_6 := INT_TO_UINT(TI.LocZone[6]);
  ORState_7 := INT_TO_UINT(O.RState[7]); OLoc_7 := INT_TO_UINT(O.T.LocZone[7]); SLoc_7 := INT_TO_UINT(TI.LocZone[7]);
  ORState_8 := INT_TO_UINT(O.RState[8]); OLoc_8 := INT_TO_UINT(O.T.LocZone[8]); SLoc_8 := INT_TO_UINT(TI.LocZone[8]);
  ORState_9 := INT_TO_UINT(O.RState[9]); OLoc_9 := INT_TO_UINT(O.T.LocZone[9]); SLoc_9 := INT_TO_UINT(TI.LocZone[9]);
  ORState_10 := INT_TO_UINT(O.RState[10]); OLoc_10 := INT_TO_UINT(O.T.LocZone[10]); SLoc_10 := INT_TO_UINT(TI.LocZone[10]);
  ORState_11 := INT_TO_UINT(O.RState[11]); OLoc_11 := INT_TO_UINT(O.T.LocZone[11]); SLoc_11 := INT_TO_UINT(TI.LocZone[11]);
  ORState_12 := INT_TO_UINT(O.RState[12]); OLoc_12 := INT_TO_UINT(O.T.LocZone[12]); SLoc_12 := INT_TO_UINT(TI.LocZone[12]);
  ORState_13 := INT_TO_UINT(O.RState[13]); OLoc_13 := INT_TO_UINT(O.T.LocZone[13]); SLoc_13 := INT_TO_UINT(TI.LocZone[13]);
  ORState_14 := INT_TO_UINT(O.RState[14]); OLoc_14 := INT_TO_UINT(O.T.LocZone[14]); SLoc_14 := INT_TO_UINT(TI.LocZone[14]);
  ORState_15 := INT_TO_UINT(O.RState[15]); OLoc_15 := INT_TO_UINT(O.T.LocZone[15]); SLoc_15 := INT_TO_UINT(TI.LocZone[15]);
  ORState_16 := INT_TO_UINT(O.RState[16]); OLoc_16 := INT_TO_UINT(O.T.LocZone[16]); SLoc_16 := INT_TO_UINT(TI.LocZone[16]);
  ORState_17 := INT_TO_UINT(O.RState[17]); OLoc_17 := INT_TO_UINT(O.T.LocZone[17]); SLoc_17 := INT_TO_UINT(TI.LocZone[17]);
  ORState_18 := INT_TO_UINT(O.RState[18]); OLoc_18 := INT_TO_UINT(O.T.LocZone[18]); SLoc_18 := INT_TO_UINT(TI.LocZone[18]);
  ONPending_1 := INT_TO_UINT(O.NPending); ONActive_1 := INT_TO_UINT(O.T.NActive); OTransfers_1 := INT_TO_UINT(O.T.TransferCount);
  OLastSeq_1 := INT_TO_UINT(O.LastSeq);
  ORecReq_1 := INT_TO_UINT(Ids.CodeOf(Slot := O.RecReq[1])); ORecReq_2 := INT_TO_UINT(Ids.CodeOf(Slot := O.RecReq[2])); ORecAck_1 := INT_TO_UINT(O.RecAck); ORecReason_1 := INT_TO_UINT(O.RecReason);
  OColReq_1 := INT_TO_UINT(Ids.CodeOf(Slot := O.ColReq[1])); OColReq_2 := INT_TO_UINT(Ids.CodeOf(Slot := O.ColReq[2])); OColRest_1 := INT_TO_UINT(Ids.CodeOf(Slot := O.RestItem[1])); OColRest_2 := INT_TO_UINT(Ids.CodeOf(Slot := O.RestItem[2]));
  OShipped_1 := INT_TO_UINT(O.NShipped); OColPaused_1 := BOOL_TO_UINT(O.Paused); ODockRefusals_1 := INT_TO_UINT(O.DockRefusals); OUDockHold_1 := BOOL_TO_UINT(U.DockFullSince >= 0); OQ502Outside_1 := BOOL_TO_UINT(P.OutsideSeated);
  OPdItem_1 := INT_TO_UINT(O.PdItem[1]); OPdRoute_1 := INT_TO_UINT(O.PdRoute[1]); OPdStable_1 := O.PdStable[1]; OPdRecv_1 := O.PdReceivedTick[1];
  IF 1 <= O.T.NActive THEN OAItem_1 := INT_TO_UINT(O.T.AItem[1]); OASender_1 := INT_TO_UINT(O.T.ASender[1]); OAReceiver_1 := INT_TO_UINT(O.T.AReceiver[1]); ELSE OAItem_1 := 0; OASender_1 := 0; OAReceiver_1 := 0; END_IF;
  OPdItem_2 := INT_TO_UINT(O.PdItem[2]); OPdRoute_2 := INT_TO_UINT(O.PdRoute[2]); OPdStable_2 := O.PdStable[2]; OPdRecv_2 := O.PdReceivedTick[2];
  IF 2 <= O.T.NActive THEN OAItem_2 := INT_TO_UINT(O.T.AItem[2]); OASender_2 := INT_TO_UINT(O.T.ASender[2]); OAReceiver_2 := INT_TO_UINT(O.T.AReceiver[2]); ELSE OAItem_2 := 0; OASender_2 := 0; OAReceiver_2 := 0; END_IF;
  OPdItem_3 := INT_TO_UINT(O.PdItem[3]); OPdRoute_3 := INT_TO_UINT(O.PdRoute[3]); OPdStable_3 := O.PdStable[3]; OPdRecv_3 := O.PdReceivedTick[3];
  IF 3 <= O.T.NActive THEN OAItem_3 := INT_TO_UINT(O.T.AItem[3]); OASender_3 := INT_TO_UINT(O.T.ASender[3]); OAReceiver_3 := INT_TO_UINT(O.T.AReceiver[3]); ELSE OAItem_3 := 0; OASender_3 := 0; OAReceiver_3 := 0; END_IF;
  OPdItem_4 := INT_TO_UINT(O.PdItem[4]); OPdRoute_4 := INT_TO_UINT(O.PdRoute[4]); OPdStable_4 := O.PdStable[4]; OPdRecv_4 := O.PdReceivedTick[4];
  IF 4 <= O.T.NActive THEN OAItem_4 := INT_TO_UINT(O.T.AItem[4]); OASender_4 := INT_TO_UINT(O.T.ASender[4]); OAReceiver_4 := INT_TO_UINT(O.T.AReceiver[4]); ELSE OAItem_4 := 0; OASender_4 := 0; OAReceiver_4 := 0; END_IF;
  OPItem_1 := INT_TO_UINT(O.T.PItem[1]); OPBits_1 := BOOL_TO_UINT(O.T.PParked[1]) + 2 * BOOL_TO_UINT(O.T.PReleased[1]) + 4 * BOOL_TO_UINT(O.T.PHasRem[1]); OCmd_1 := LREAL_TO_LINT(O.T.Cmd[1] * 1099511627776.0);
  OPItem_2 := INT_TO_UINT(O.T.PItem[2]); OPBits_2 := BOOL_TO_UINT(O.T.PParked[2]) + 2 * BOOL_TO_UINT(O.T.PReleased[2]) + 4 * BOOL_TO_UINT(O.T.PHasRem[2]); OCmd_2 := LREAL_TO_LINT(O.T.Cmd[2] * 1099511627776.0);
  OPItem_3 := INT_TO_UINT(O.T.PItem[3]); OPBits_3 := BOOL_TO_UINT(O.T.PParked[3]) + 2 * BOOL_TO_UINT(O.T.PReleased[3]) + 4 * BOOL_TO_UINT(O.T.PHasRem[3]); OCmd_3 := LREAL_TO_LINT(O.T.Cmd[3] * 1099511627776.0);
  OPItem_4 := INT_TO_UINT(O.T.PItem[4]); OPBits_4 := BOOL_TO_UINT(O.T.PParked[4]) + 2 * BOOL_TO_UINT(O.T.PReleased[4]) + 4 * BOOL_TO_UINT(O.T.PHasRem[4]); OCmd_4 := LREAL_TO_LINT(O.T.Cmd[4] * 1099511627776.0);
  OPItem_5 := INT_TO_UINT(O.T.PItem[5]); OPBits_5 := BOOL_TO_UINT(O.T.PParked[5]) + 2 * BOOL_TO_UINT(O.T.PReleased[5]) + 4 * BOOL_TO_UINT(O.T.PHasRem[5]); OCmd_5 := LREAL_TO_LINT(O.T.Cmd[5] * 1099511627776.0);
  OPItem_6 := INT_TO_UINT(O.T.PItem[6]); OPBits_6 := BOOL_TO_UINT(O.T.PParked[6]) + 2 * BOOL_TO_UINT(O.T.PReleased[6]) + 4 * BOOL_TO_UINT(O.T.PHasRem[6]); OCmd_6 := LREAL_TO_LINT(O.T.Cmd[6] * 1099511627776.0);
  OPItem_7 := INT_TO_UINT(O.T.PItem[7]); OPBits_7 := BOOL_TO_UINT(O.T.PParked[7]) + 2 * BOOL_TO_UINT(O.T.PReleased[7]) + 4 * BOOL_TO_UINT(O.T.PHasRem[7]); OCmd_7 := LREAL_TO_LINT(O.T.Cmd[7] * 1099511627776.0);
  OPItem_8 := INT_TO_UINT(O.T.PItem[8]); OPBits_8 := BOOL_TO_UINT(O.T.PParked[8]) + 2 * BOOL_TO_UINT(O.T.PReleased[8]) + 4 * BOOL_TO_UINT(O.T.PHasRem[8]); OCmd_8 := LREAL_TO_LINT(O.T.Cmd[8] * 1099511627776.0);
  OPItem_9 := INT_TO_UINT(O.T.PItem[9]); OPBits_9 := BOOL_TO_UINT(O.T.PParked[9]) + 2 * BOOL_TO_UINT(O.T.PReleased[9]) + 4 * BOOL_TO_UINT(O.T.PHasRem[9]); OCmd_9 := LREAL_TO_LINT(O.T.Cmd[9] * 1099511627776.0);
  OPItem_10 := INT_TO_UINT(O.T.PItem[10]); OPBits_10 := BOOL_TO_UINT(O.T.PParked[10]) + 2 * BOOL_TO_UINT(O.T.PReleased[10]) + 4 * BOOL_TO_UINT(O.T.PHasRem[10]); OCmd_10 := LREAL_TO_LINT(O.T.Cmd[10] * 1099511627776.0);
  OPItem_11 := INT_TO_UINT(O.T.PItem[11]); OPBits_11 := BOOL_TO_UINT(O.T.PParked[11]) + 2 * BOOL_TO_UINT(O.T.PReleased[11]) + 4 * BOOL_TO_UINT(O.T.PHasRem[11]); OCmd_11 := LREAL_TO_LINT(O.T.Cmd[11] * 1099511627776.0);
  OPItem_12 := INT_TO_UINT(O.T.PItem[12]); OPBits_12 := BOOL_TO_UINT(O.T.PParked[12]) + 2 * BOOL_TO_UINT(O.T.PReleased[12]) + 4 * BOOL_TO_UINT(O.T.PHasRem[12]); OCmd_12 := LREAL_TO_LINT(O.T.Cmd[12] * 1099511627776.0);
  OPItem_13 := INT_TO_UINT(O.T.PItem[13]); OPBits_13 := BOOL_TO_UINT(O.T.PParked[13]) + 2 * BOOL_TO_UINT(O.T.PReleased[13]) + 4 * BOOL_TO_UINT(O.T.PHasRem[13]); OCmd_13 := LREAL_TO_LINT(O.T.Cmd[13] * 1099511627776.0);
  OPItem_14 := INT_TO_UINT(O.T.PItem[14]); OPBits_14 := BOOL_TO_UINT(O.T.PParked[14]) + 2 * BOOL_TO_UINT(O.T.PReleased[14]) + 4 * BOOL_TO_UINT(O.T.PHasRem[14]); OCmd_14 := LREAL_TO_LINT(O.T.Cmd[14] * 1099511627776.0);
  OPItem_15 := INT_TO_UINT(O.T.PItem[15]); OPBits_15 := BOOL_TO_UINT(O.T.PParked[15]) + 2 * BOOL_TO_UINT(O.T.PReleased[15]) + 4 * BOOL_TO_UINT(O.T.PHasRem[15]); OCmd_15 := LREAL_TO_LINT(O.T.Cmd[15] * 1099511627776.0);
  OPItem_16 := INT_TO_UINT(O.T.PItem[16]); OPBits_16 := BOOL_TO_UINT(O.T.PParked[16]) + 2 * BOOL_TO_UINT(O.T.PReleased[16]) + 4 * BOOL_TO_UINT(O.T.PHasRem[16]); OCmd_16 := LREAL_TO_LINT(O.T.Cmd[16] * 1099511627776.0);
  KState_1 := INT_TO_UINT(CapA.State); KCBody_1 := INT_TO_UINT(CapA.Body); KCLid_1 := INT_TO_UINT(CapA.Lid); KPusher_1 := INT_TO_UINT(CapA.CPusher); KNClaims_1 := INT_TO_UINT(CapA.NClaims);
  KCmd_1 := BOOL_TO_UINT(CapA.CHold) + 2 * BOOL_TO_UINT(CapA.CGuidesClose) + 4 * BOOL_TO_UINT(CapA.CBodyStopDown) + 8 * BOOL_TO_UINT(CapA.CSourceStopDown) + 16 * BOOL_TO_UINT(CapA.CPusherDown) + 32 * BOOL_TO_UINT(CapA.CFingersOut) + 64 * BOOL_TO_UINT(CapA.CHeadDown) + 128 * BOOL_TO_UINT(CapA.CCreep) + 256 * BOOL_TO_UINT(CapA.CSourceBelt) + 512 * BOOL_TO_UINT(CapA.CDeparture);
  KSince_1 := CapA.Since; KStateSince_1 := CapA.StateSince; IF CapA.NClaims > 0 THEN KClaimTick_1 := CapA.ClaimTick[CapA.LastClaim]; ELSE KClaimTick_1 := -1; END_IF;
  FState_1 := INT_TO_UINT(FA.State); FCItem_1 := INT_TO_UINT(FA.Item); FNDone_1 := INT_TO_UINT(FA.NDone);
  FCmd_1 := BOOL_TO_UINT(FA.CClamp) + 2 * BOOL_TO_UINT(FA.CNozzle) + 4 * BOOL_TO_UINT(FA.CValve) + 8 * BOOL_TO_UINT(FA.CDeparture) + 16 * BOOL_TO_UINT(FA.CFeed);
  FFiltered_1 := LREAL_TO_LINT(FA.Filtered * 1099511627776.0); FSince_1 := FA.ClampSince; FSettle_1 := FA.SettleSince; IF FA.NDone > 0 THEN FDoneLoad_1 := LREAL_TO_LINT(FA.DoneLoad[FA.LastDone] * 1099511627776.0); ELSE FDoneLoad_1 := 0; END_IF;
  WItem_1 := INT_TO_UINT(WA.Item); WNSamples_1 := INT_TO_UINT(WA.NSamples); WPermit_1 := BOOL_TO_UINT(WA.Permit); WNClaims_1 := INT_TO_UINT(WA.NClaims); WSince_1 := WA.Since; IF WA.NClaims > 0 THEN WClaimGross_1 := LREAL_TO_LINT(WA.LastGross * 1099511627776.0); ELSE WClaimGross_1 := 0; END_IF;
  KState_2 := INT_TO_UINT(CapB.State); KCBody_2 := INT_TO_UINT(CapB.Body); KCLid_2 := INT_TO_UINT(CapB.Lid); KPusher_2 := INT_TO_UINT(CapB.CPusher); KNClaims_2 := INT_TO_UINT(CapB.NClaims);
  KCmd_2 := BOOL_TO_UINT(CapB.CHold) + 2 * BOOL_TO_UINT(CapB.CGuidesClose) + 4 * BOOL_TO_UINT(CapB.CBodyStopDown) + 8 * BOOL_TO_UINT(CapB.CSourceStopDown) + 16 * BOOL_TO_UINT(CapB.CPusherDown) + 32 * BOOL_TO_UINT(CapB.CFingersOut) + 64 * BOOL_TO_UINT(CapB.CHeadDown) + 128 * BOOL_TO_UINT(CapB.CCreep) + 256 * BOOL_TO_UINT(CapB.CSourceBelt) + 512 * BOOL_TO_UINT(CapB.CDeparture);
  KSince_2 := CapB.Since; KStateSince_2 := CapB.StateSince; IF CapB.NClaims > 0 THEN KClaimTick_2 := CapB.ClaimTick[CapB.LastClaim]; ELSE KClaimTick_2 := -1; END_IF;
  FState_2 := INT_TO_UINT(FB.State); FCItem_2 := INT_TO_UINT(FB.Item); FNDone_2 := INT_TO_UINT(FB.NDone);
  IF C_Allow THEN
  FCmd_2 := BOOL_TO_UINT(FB.CClamp) + 2 * BOOL_TO_UINT(FB.CNozzle) + 4 * BOOL_TO_UINT(FB.CValve) + 8 * BOOL_TO_UINT(FB.CDeparture) + 16 * BOOL_TO_UINT(FB.CFeed);
  ELSE FCmd_2 := 0; END_IF;
  FFiltered_2 := LREAL_TO_LINT(FB.Filtered * 1099511627776.0); FSince_2 := FB.ClampSince; FSettle_2 := FB.SettleSince; IF FB.NDone > 0 THEN FDoneLoad_2 := LREAL_TO_LINT(FB.DoneLoad[FB.LastDone] * 1099511627776.0); ELSE FDoneLoad_2 := 0; END_IF;
  WItem_2 := INT_TO_UINT(WB.Item); WNSamples_2 := INT_TO_UINT(WB.NSamples); WPermit_2 := BOOL_TO_UINT(WB.Permit); WNClaims_2 := INT_TO_UINT(WB.NClaims); WSince_2 := WB.Since; IF WB.NClaims > 0 THEN WClaimGross_2 := LREAL_TO_LINT(WB.LastGross * 1099511627776.0); ELSE WClaimGross_2 := 0; END_IF;
  SPItem_1 := INT_TO_UINT(TI.PItem[1]); SPBits_1 := BOOL_TO_UINT(TI.PParked[1]) + 2 * BOOL_TO_UINT(TI.PReleased[1]) + 4 * BOOL_TO_UINT(TI.PHasRem[1]); SCmd_1 := LREAL_TO_LINT(TI.Cmd[1] * 1099511627776.0); SPParkTick_1 := TI.PParkTick[1]; IF TI.PHasRem[1] THEN SPRem_1 := LREAL_TO_LINT(TI.PRem[1] * 1099511627776.0); ELSE SPRem_1 := 0; END_IF;
  SPItem_2 := INT_TO_UINT(TI.PItem[2]); SPBits_2 := BOOL_TO_UINT(TI.PParked[2]) + 2 * BOOL_TO_UINT(TI.PReleased[2]) + 4 * BOOL_TO_UINT(TI.PHasRem[2]); SCmd_2 := LREAL_TO_LINT(TI.Cmd[2] * 1099511627776.0); SPParkTick_2 := TI.PParkTick[2]; IF TI.PHasRem[2] THEN SPRem_2 := LREAL_TO_LINT(TI.PRem[2] * 1099511627776.0); ELSE SPRem_2 := 0; END_IF;
  SPItem_3 := INT_TO_UINT(TI.PItem[3]); SPBits_3 := BOOL_TO_UINT(TI.PParked[3]) + 2 * BOOL_TO_UINT(TI.PReleased[3]) + 4 * BOOL_TO_UINT(TI.PHasRem[3]); SCmd_3 := LREAL_TO_LINT(TI.Cmd[3] * 1099511627776.0); SPParkTick_3 := TI.PParkTick[3]; IF TI.PHasRem[3] THEN SPRem_3 := LREAL_TO_LINT(TI.PRem[3] * 1099511627776.0); ELSE SPRem_3 := 0; END_IF;
  SPItem_4 := INT_TO_UINT(TI.PItem[4]); SPBits_4 := BOOL_TO_UINT(TI.PParked[4]) + 2 * BOOL_TO_UINT(TI.PReleased[4]) + 4 * BOOL_TO_UINT(TI.PHasRem[4]); SCmd_4 := LREAL_TO_LINT(TI.Cmd[4] * 1099511627776.0); SPParkTick_4 := TI.PParkTick[4]; IF TI.PHasRem[4] THEN SPRem_4 := LREAL_TO_LINT(TI.PRem[4] * 1099511627776.0); ELSE SPRem_4 := 0; END_IF;
  SPItem_5 := INT_TO_UINT(TI.PItem[5]); SPBits_5 := BOOL_TO_UINT(TI.PParked[5]) + 2 * BOOL_TO_UINT(TI.PReleased[5]) + 4 * BOOL_TO_UINT(TI.PHasRem[5]); SCmd_5 := LREAL_TO_LINT(TI.Cmd[5] * 1099511627776.0); SPParkTick_5 := TI.PParkTick[5]; IF TI.PHasRem[5] THEN SPRem_5 := LREAL_TO_LINT(TI.PRem[5] * 1099511627776.0); ELSE SPRem_5 := 0; END_IF;
  SPItem_6 := INT_TO_UINT(TI.PItem[6]); SPBits_6 := BOOL_TO_UINT(TI.PParked[6]) + 2 * BOOL_TO_UINT(TI.PReleased[6]) + 4 * BOOL_TO_UINT(TI.PHasRem[6]); SCmd_6 := LREAL_TO_LINT(TI.Cmd[6] * 1099511627776.0); SPParkTick_6 := TI.PParkTick[6]; IF TI.PHasRem[6] THEN SPRem_6 := LREAL_TO_LINT(TI.PRem[6] * 1099511627776.0); ELSE SPRem_6 := 0; END_IF;
  SPItem_7 := INT_TO_UINT(TI.PItem[7]); SPBits_7 := BOOL_TO_UINT(TI.PParked[7]) + 2 * BOOL_TO_UINT(TI.PReleased[7]) + 4 * BOOL_TO_UINT(TI.PHasRem[7]); SCmd_7 := LREAL_TO_LINT(TI.Cmd[7] * 1099511627776.0); SPParkTick_7 := TI.PParkTick[7]; IF TI.PHasRem[7] THEN SPRem_7 := LREAL_TO_LINT(TI.PRem[7] * 1099511627776.0); ELSE SPRem_7 := 0; END_IF;
  SPItem_8 := INT_TO_UINT(TI.PItem[8]); SPBits_8 := BOOL_TO_UINT(TI.PParked[8]) + 2 * BOOL_TO_UINT(TI.PReleased[8]) + 4 * BOOL_TO_UINT(TI.PHasRem[8]); SCmd_8 := LREAL_TO_LINT(TI.Cmd[8] * 1099511627776.0); SPParkTick_8 := TI.PParkTick[8]; IF TI.PHasRem[8] THEN SPRem_8 := LREAL_TO_LINT(TI.PRem[8] * 1099511627776.0); ELSE SPRem_8 := 0; END_IF;
  SPItem_9 := INT_TO_UINT(TI.PItem[9]); SPBits_9 := BOOL_TO_UINT(TI.PParked[9]) + 2 * BOOL_TO_UINT(TI.PReleased[9]) + 4 * BOOL_TO_UINT(TI.PHasRem[9]); SCmd_9 := LREAL_TO_LINT(TI.Cmd[9] * 1099511627776.0); SPParkTick_9 := TI.PParkTick[9]; IF TI.PHasRem[9] THEN SPRem_9 := LREAL_TO_LINT(TI.PRem[9] * 1099511627776.0); ELSE SPRem_9 := 0; END_IF;
  SPItem_10 := INT_TO_UINT(TI.PItem[10]); SPBits_10 := BOOL_TO_UINT(TI.PParked[10]) + 2 * BOOL_TO_UINT(TI.PReleased[10]) + 4 * BOOL_TO_UINT(TI.PHasRem[10]); SCmd_10 := LREAL_TO_LINT(TI.Cmd[10] * 1099511627776.0); SPParkTick_10 := TI.PParkTick[10]; IF TI.PHasRem[10] THEN SPRem_10 := LREAL_TO_LINT(TI.PRem[10] * 1099511627776.0); ELSE SPRem_10 := 0; END_IF;
  SPItem_11 := INT_TO_UINT(TI.PItem[11]); SPBits_11 := BOOL_TO_UINT(TI.PParked[11]) + 2 * BOOL_TO_UINT(TI.PReleased[11]) + 4 * BOOL_TO_UINT(TI.PHasRem[11]); SCmd_11 := LREAL_TO_LINT(TI.Cmd[11] * 1099511627776.0); SPParkTick_11 := TI.PParkTick[11]; IF TI.PHasRem[11] THEN SPRem_11 := LREAL_TO_LINT(TI.PRem[11] * 1099511627776.0); ELSE SPRem_11 := 0; END_IF;
  SPItem_12 := INT_TO_UINT(TI.PItem[12]); SPBits_12 := BOOL_TO_UINT(TI.PParked[12]) + 2 * BOOL_TO_UINT(TI.PReleased[12]) + 4 * BOOL_TO_UINT(TI.PHasRem[12]); SCmd_12 := LREAL_TO_LINT(TI.Cmd[12] * 1099511627776.0); SPParkTick_12 := TI.PParkTick[12]; IF TI.PHasRem[12] THEN SPRem_12 := LREAL_TO_LINT(TI.PRem[12] * 1099511627776.0); ELSE SPRem_12 := 0; END_IF;
  SPItem_13 := INT_TO_UINT(TI.PItem[13]); SPBits_13 := BOOL_TO_UINT(TI.PParked[13]) + 2 * BOOL_TO_UINT(TI.PReleased[13]) + 4 * BOOL_TO_UINT(TI.PHasRem[13]); SCmd_13 := LREAL_TO_LINT(TI.Cmd[13] * 1099511627776.0); SPParkTick_13 := TI.PParkTick[13]; IF TI.PHasRem[13] THEN SPRem_13 := LREAL_TO_LINT(TI.PRem[13] * 1099511627776.0); ELSE SPRem_13 := 0; END_IF;
  SPItem_14 := INT_TO_UINT(TI.PItem[14]); SPBits_14 := BOOL_TO_UINT(TI.PParked[14]) + 2 * BOOL_TO_UINT(TI.PReleased[14]) + 4 * BOOL_TO_UINT(TI.PHasRem[14]); SCmd_14 := LREAL_TO_LINT(TI.Cmd[14] * 1099511627776.0); SPParkTick_14 := TI.PParkTick[14]; IF TI.PHasRem[14] THEN SPRem_14 := LREAL_TO_LINT(TI.PRem[14] * 1099511627776.0); ELSE SPRem_14 := 0; END_IF;
  SPItem_15 := INT_TO_UINT(TI.PItem[15]); SPBits_15 := BOOL_TO_UINT(TI.PParked[15]) + 2 * BOOL_TO_UINT(TI.PReleased[15]) + 4 * BOOL_TO_UINT(TI.PHasRem[15]); SCmd_15 := LREAL_TO_LINT(TI.Cmd[15] * 1099511627776.0); SPParkTick_15 := TI.PParkTick[15]; IF TI.PHasRem[15] THEN SPRem_15 := LREAL_TO_LINT(TI.PRem[15] * 1099511627776.0); ELSE SPRem_15 := 0; END_IF;
  SPItem_16 := INT_TO_UINT(TI.PItem[16]); SPBits_16 := BOOL_TO_UINT(TI.PParked[16]) + 2 * BOOL_TO_UINT(TI.PReleased[16]) + 4 * BOOL_TO_UINT(TI.PHasRem[16]); SCmd_16 := LREAL_TO_LINT(TI.Cmd[16] * 1099511627776.0); SPParkTick_16 := TI.PParkTick[16]; IF TI.PHasRem[16] THEN SPRem_16 := LREAL_TO_LINT(TI.PRem[16] * 1099511627776.0); ELSE SPRem_16 := 0; END_IF;
  SPItem_17 := INT_TO_UINT(TI.PItem[17]); SPBits_17 := BOOL_TO_UINT(TI.PParked[17]) + 2 * BOOL_TO_UINT(TI.PReleased[17]) + 4 * BOOL_TO_UINT(TI.PHasRem[17]); SCmd_17 := LREAL_TO_LINT(TI.Cmd[17] * 1099511627776.0); SPParkTick_17 := TI.PParkTick[17]; IF TI.PHasRem[17] THEN SPRem_17 := LREAL_TO_LINT(TI.PRem[17] * 1099511627776.0); ELSE SPRem_17 := 0; END_IF;
  SPItem_18 := INT_TO_UINT(TI.PItem[18]); SPBits_18 := BOOL_TO_UINT(TI.PParked[18]) + 2 * BOOL_TO_UINT(TI.PReleased[18]) + 4 * BOOL_TO_UINT(TI.PHasRem[18]); SCmd_18 := LREAL_TO_LINT(TI.Cmd[18] * 1099511627776.0); SPParkTick_18 := TI.PParkTick[18]; IF TI.PHasRem[18] THEN SPRem_18 := LREAL_TO_LINT(TI.PRem[18] * 1099511627776.0); ELSE SPRem_18 := 0; END_IF;
  SPItem_19 := INT_TO_UINT(TI.PItem[19]); SPBits_19 := BOOL_TO_UINT(TI.PParked[19]) + 2 * BOOL_TO_UINT(TI.PReleased[19]) + 4 * BOOL_TO_UINT(TI.PHasRem[19]); SCmd_19 := LREAL_TO_LINT(TI.Cmd[19] * 1099511627776.0); SPParkTick_19 := TI.PParkTick[19]; IF TI.PHasRem[19] THEN SPRem_19 := LREAL_TO_LINT(TI.PRem[19] * 1099511627776.0); ELSE SPRem_19 := 0; END_IF;
  SPItem_20 := INT_TO_UINT(TI.PItem[20]); SPBits_20 := BOOL_TO_UINT(TI.PParked[20]) + 2 * BOOL_TO_UINT(TI.PReleased[20]) + 4 * BOOL_TO_UINT(TI.PHasRem[20]); SCmd_20 := LREAL_TO_LINT(TI.Cmd[20] * 1099511627776.0); SPParkTick_20 := TI.PParkTick[20]; IF TI.PHasRem[20] THEN SPRem_20 := LREAL_TO_LINT(TI.PRem[20] * 1099511627776.0); ELSE SPRem_20 := 0; END_IF;
  SPItem_21 := INT_TO_UINT(TI.PItem[21]); SPBits_21 := BOOL_TO_UINT(TI.PParked[21]) + 2 * BOOL_TO_UINT(TI.PReleased[21]) + 4 * BOOL_TO_UINT(TI.PHasRem[21]); SCmd_21 := LREAL_TO_LINT(TI.Cmd[21] * 1099511627776.0); SPParkTick_21 := TI.PParkTick[21]; IF TI.PHasRem[21] THEN SPRem_21 := LREAL_TO_LINT(TI.PRem[21] * 1099511627776.0); ELSE SPRem_21 := 0; END_IF;
  SPItem_22 := INT_TO_UINT(TI.PItem[22]); SPBits_22 := BOOL_TO_UINT(TI.PParked[22]) + 2 * BOOL_TO_UINT(TI.PReleased[22]) + 4 * BOOL_TO_UINT(TI.PHasRem[22]); SCmd_22 := LREAL_TO_LINT(TI.Cmd[22] * 1099511627776.0); SPParkTick_22 := TI.PParkTick[22]; IF TI.PHasRem[22] THEN SPRem_22 := LREAL_TO_LINT(TI.PRem[22] * 1099511627776.0); ELSE SPRem_22 := 0; END_IF;
  SPItem_23 := INT_TO_UINT(TI.PItem[23]); SPBits_23 := BOOL_TO_UINT(TI.PParked[23]) + 2 * BOOL_TO_UINT(TI.PReleased[23]) + 4 * BOOL_TO_UINT(TI.PHasRem[23]); SCmd_23 := LREAL_TO_LINT(TI.Cmd[23] * 1099511627776.0); SPParkTick_23 := TI.PParkTick[23]; IF TI.PHasRem[23] THEN SPRem_23 := LREAL_TO_LINT(TI.PRem[23] * 1099511627776.0); ELSE SPRem_23 := 0; END_IF;
  SPItem_24 := INT_TO_UINT(TI.PItem[24]); SPBits_24 := BOOL_TO_UINT(TI.PParked[24]) + 2 * BOOL_TO_UINT(TI.PReleased[24]) + 4 * BOOL_TO_UINT(TI.PHasRem[24]); SCmd_24 := LREAL_TO_LINT(TI.Cmd[24] * 1099511627776.0); SPParkTick_24 := TI.PParkTick[24]; IF TI.PHasRem[24] THEN SPRem_24 := LREAL_TO_LINT(TI.PRem[24] * 1099511627776.0); ELSE SPRem_24 := 0; END_IF;
  SPItem_25 := INT_TO_UINT(TI.PItem[25]); SPBits_25 := BOOL_TO_UINT(TI.PParked[25]) + 2 * BOOL_TO_UINT(TI.PReleased[25]) + 4 * BOOL_TO_UINT(TI.PHasRem[25]); SCmd_25 := LREAL_TO_LINT(TI.Cmd[25] * 1099511627776.0); SPParkTick_25 := TI.PParkTick[25]; IF TI.PHasRem[25] THEN SPRem_25 := LREAL_TO_LINT(TI.PRem[25] * 1099511627776.0); ELSE SPRem_25 := 0; END_IF;
  SPItem_26 := INT_TO_UINT(TI.PItem[26]); SPBits_26 := BOOL_TO_UINT(TI.PParked[26]) + 2 * BOOL_TO_UINT(TI.PReleased[26]) + 4 * BOOL_TO_UINT(TI.PHasRem[26]); SCmd_26 := LREAL_TO_LINT(TI.Cmd[26] * 1099511627776.0); SPParkTick_26 := TI.PParkTick[26]; IF TI.PHasRem[26] THEN SPRem_26 := LREAL_TO_LINT(TI.PRem[26] * 1099511627776.0); ELSE SPRem_26 := 0; END_IF;
  SPItem_27 := INT_TO_UINT(TI.PItem[27]); SPBits_27 := BOOL_TO_UINT(TI.PParked[27]) + 2 * BOOL_TO_UINT(TI.PReleased[27]) + 4 * BOOL_TO_UINT(TI.PHasRem[27]); SCmd_27 := LREAL_TO_LINT(TI.Cmd[27] * 1099511627776.0); SPParkTick_27 := TI.PParkTick[27]; IF TI.PHasRem[27] THEN SPRem_27 := LREAL_TO_LINT(TI.PRem[27] * 1099511627776.0); ELSE SPRem_27 := 0; END_IF;
  SPItem_28 := INT_TO_UINT(TI.PItem[28]); SPBits_28 := BOOL_TO_UINT(TI.PParked[28]) + 2 * BOOL_TO_UINT(TI.PReleased[28]) + 4 * BOOL_TO_UINT(TI.PHasRem[28]); SCmd_28 := LREAL_TO_LINT(TI.Cmd[28] * 1099511627776.0); SPParkTick_28 := TI.PParkTick[28]; IF TI.PHasRem[28] THEN SPRem_28 := LREAL_TO_LINT(TI.PRem[28] * 1099511627776.0); ELSE SPRem_28 := 0; END_IF;
  SPItem_29 := INT_TO_UINT(TI.PItem[29]); SPBits_29 := BOOL_TO_UINT(TI.PParked[29]) + 2 * BOOL_TO_UINT(TI.PReleased[29]) + 4 * BOOL_TO_UINT(TI.PHasRem[29]); SCmd_29 := LREAL_TO_LINT(TI.Cmd[29] * 1099511627776.0); SPParkTick_29 := TI.PParkTick[29]; IF TI.PHasRem[29] THEN SPRem_29 := LREAL_TO_LINT(TI.PRem[29] * 1099511627776.0); ELSE SPRem_29 := 0; END_IF;
  SPItem_30 := INT_TO_UINT(TI.PItem[30]); SPBits_30 := BOOL_TO_UINT(TI.PParked[30]) + 2 * BOOL_TO_UINT(TI.PReleased[30]) + 4 * BOOL_TO_UINT(TI.PHasRem[30]); SCmd_30 := LREAL_TO_LINT(TI.Cmd[30] * 1099511627776.0); SPParkTick_30 := TI.PParkTick[30]; IF TI.PHasRem[30] THEN SPRem_30 := LREAL_TO_LINT(TI.PRem[30] * 1099511627776.0); ELSE SPRem_30 := 0; END_IF;
  SPItem_31 := INT_TO_UINT(TI.PItem[31]); SPBits_31 := BOOL_TO_UINT(TI.PParked[31]) + 2 * BOOL_TO_UINT(TI.PReleased[31]) + 4 * BOOL_TO_UINT(TI.PHasRem[31]); SCmd_31 := LREAL_TO_LINT(TI.Cmd[31] * 1099511627776.0); SPParkTick_31 := TI.PParkTick[31]; IF TI.PHasRem[31] THEN SPRem_31 := LREAL_TO_LINT(TI.PRem[31] * 1099511627776.0); ELSE SPRem_31 := 0; END_IF;
  SPItem_32 := INT_TO_UINT(TI.PItem[32]); SPBits_32 := BOOL_TO_UINT(TI.PParked[32]) + 2 * BOOL_TO_UINT(TI.PReleased[32]) + 4 * BOOL_TO_UINT(TI.PHasRem[32]); SCmd_32 := LREAL_TO_LINT(TI.Cmd[32] * 1099511627776.0); SPParkTick_32 := TI.PParkTick[32]; IF TI.PHasRem[32] THEN SPRem_32 := LREAL_TO_LINT(TI.PRem[32] * 1099511627776.0); ELSE SPRem_32 := 0; END_IF;
  IF 1 <= TI.NActive THEN SAItem_1 := INT_TO_UINT(TI.AItem[1]); SASender_1 := INT_TO_UINT(TI.ASender[1]); SAReceiver_1 := INT_TO_UINT(TI.AReceiver[1]); ELSE SAItem_1 := 0; SASender_1 := 0; SAReceiver_1 := 0; END_IF;
  IF 2 <= TI.NActive THEN SAItem_2 := INT_TO_UINT(TI.AItem[2]); SASender_2 := INT_TO_UINT(TI.ASender[2]); SAReceiver_2 := INT_TO_UINT(TI.AReceiver[2]); ELSE SAItem_2 := 0; SASender_2 := 0; SAReceiver_2 := 0; END_IF;
  IF 3 <= TI.NActive THEN SAItem_3 := INT_TO_UINT(TI.AItem[3]); SASender_3 := INT_TO_UINT(TI.ASender[3]); SAReceiver_3 := INT_TO_UINT(TI.AReceiver[3]); ELSE SAItem_3 := 0; SASender_3 := 0; SAReceiver_3 := 0; END_IF;
  IF 4 <= TI.NActive THEN SAItem_4 := INT_TO_UINT(TI.AItem[4]); SASender_4 := INT_TO_UINT(TI.ASender[4]); SAReceiver_4 := INT_TO_UINT(TI.AReceiver[4]); ELSE SAItem_4 := 0; SASender_4 := 0; SAReceiver_4 := 0; END_IF;
  IF 5 <= TI.NActive THEN SAItem_5 := INT_TO_UINT(TI.AItem[5]); SASender_5 := INT_TO_UINT(TI.ASender[5]); SAReceiver_5 := INT_TO_UINT(TI.AReceiver[5]); ELSE SAItem_5 := 0; SASender_5 := 0; SAReceiver_5 := 0; END_IF;
  IF 6 <= TI.NActive THEN SAItem_6 := INT_TO_UINT(TI.AItem[6]); SASender_6 := INT_TO_UINT(TI.ASender[6]); SAReceiver_6 := INT_TO_UINT(TI.AReceiver[6]); ELSE SAItem_6 := 0; SASender_6 := 0; SAReceiver_6 := 0; END_IF;
  IF 7 <= TI.NActive THEN SAItem_7 := INT_TO_UINT(TI.AItem[7]); SASender_7 := INT_TO_UINT(TI.ASender[7]); SAReceiver_7 := INT_TO_UINT(TI.AReceiver[7]); ELSE SAItem_7 := 0; SASender_7 := 0; SAReceiver_7 := 0; END_IF;
  IF 8 <= TI.NActive THEN SAItem_8 := INT_TO_UINT(TI.AItem[8]); SASender_8 := INT_TO_UINT(TI.ASender[8]); SAReceiver_8 := INT_TO_UINT(TI.AReceiver[8]); ELSE SAItem_8 := 0; SASender_8 := 0; SAReceiver_8 := 0; END_IF;
  SNActive_1 := INT_TO_UINT(TI.NActive); STransfers_1 := INT_TO_UINT(TI.TransferCount); SNExt_1 := INT_TO_UINT(TI.NExt); SXLastSeq_1 := INT_TO_UINT(TI.XLastSeq);
  SXState_1 := INT_TO_UINT(TI.XState[1]);
  SXState_2 := INT_TO_UINT(TI.XState[2]);
  SXState_3 := INT_TO_UINT(TI.XState[3]);
  SXState_4 := INT_TO_UINT(TI.XState[4]);
  Overflow_1 := BOOL_TO_UINT(TI.Overflow OR O.Overflow OR O.T.Overflow OR WA.Overflow OR WB.Overflow);
  IdFault_1 := INT_TO_UINT(Ids.Fault); IdFaultCode_1 := INT_TO_UINT(Ids.FaultCode); IdBinds_1 := INT_TO_UINT(Ids.NBinds); IdFrees_1 := INT_TO_UINT(Ids.NFrees); IdBindSlot_1 := INT_TO_UINT(Ids.BindSlot[1]); IdBindSlot_2 := INT_TO_UINT(Ids.BindSlot[2]);
  IdOverflow_1 := BOOL_TO_UINT(O.Overflow) + 2 * BOOL_TO_UINT(TI.XOverflow) + 4 * BOOL_TO_UINT(NCompleted > 4);
  IdSlotHi_1 := INT_TO_UINT(TI.LocZone[19] + 64 * O.T.LocZone[19] + 2048 * O.RState[19]);
  IdSlotHi_2 := INT_TO_UINT(TI.LocZone[20] + 64 * O.T.LocZone[20] + 2048 * O.RState[20]);
  IdSlotHi_3 := INT_TO_UINT(TI.LocZone[21] + 64 * O.T.LocZone[21] + 2048 * O.RState[21]);
  IdSlotHi_4 := INT_TO_UINT(TI.LocZone[22] + 64 * O.T.LocZone[22] + 2048 * O.RState[22]);
  IdSlotHi_5 := INT_TO_UINT(TI.LocZone[23] + 64 * O.T.LocZone[23] + 2048 * O.RState[23]);
  IdSlotHi_6 := INT_TO_UINT(TI.LocZone[24] + 64 * O.T.LocZone[24] + 2048 * O.RState[24]);
  IdSlotHi_7 := INT_TO_UINT(TI.LocZone[25] + 64 * O.T.LocZone[25] + 2048 * O.RState[25]);
  IdSlotHi_8 := INT_TO_UINT(TI.LocZone[26] + 64 * O.T.LocZone[26] + 2048 * O.RState[26]);
  IdSlotHi_9 := INT_TO_UINT(TI.LocZone[27] + 64 * O.T.LocZone[27] + 2048 * O.RState[27]);
  IdSlotHi_10 := INT_TO_UINT(TI.LocZone[28] + 64 * O.T.LocZone[28] + 2048 * O.RState[28]);
  IdSlotHi_11 := INT_TO_UINT(TI.LocZone[29] + 64 * O.T.LocZone[29] + 2048 * O.RState[29]);
  IdSlotHi_12 := INT_TO_UINT(TI.LocZone[30] + 64 * O.T.LocZone[30] + 2048 * O.RState[30]);
  IdSlotHi_13 := INT_TO_UINT(TI.LocZone[31] + 64 * O.T.LocZone[31] + 2048 * O.RState[31]);
  IdSlotHi_14 := INT_TO_UINT(TI.LocZone[32] + 64 * O.T.LocZone[32] + 2048 * O.RState[32]);
  IdSlotHi_15 := INT_TO_UINT(TI.LocZone[33] + 64 * O.T.LocZone[33] + 2048 * O.RState[33]);
  IdSlotHi_16 := INT_TO_UINT(TI.LocZone[34] + 64 * O.T.LocZone[34] + 2048 * O.RState[34]);
  IdSlotHi_17 := INT_TO_UINT(TI.LocZone[35] + 64 * O.T.LocZone[35] + 2048 * O.RState[35]);
  IdSlotHi_18 := INT_TO_UINT(TI.LocZone[36] + 64 * O.T.LocZone[36] + 2048 * O.RState[36]);
  IdSlotHi_19 := INT_TO_UINT(TI.LocZone[37] + 64 * O.T.LocZone[37] + 2048 * O.RState[37]);
  IdSlotHi_20 := INT_TO_UINT(TI.LocZone[38] + 64 * O.T.LocZone[38] + 2048 * O.RState[38]);
  IdSlotHi_21 := INT_TO_UINT(TI.LocZone[39] + 64 * O.T.LocZone[39] + 2048 * O.RState[39]);
  IdSlotHi_22 := INT_TO_UINT(TI.LocZone[40] + 64 * O.T.LocZone[40] + 2048 * O.RState[40]);
  IdSlotHi_23 := INT_TO_UINT(TI.LocZone[41] + 64 * O.T.LocZone[41] + 2048 * O.RState[41]);
  IdSlotHi_24 := INT_TO_UINT(TI.LocZone[42] + 64 * O.T.LocZone[42] + 2048 * O.RState[42]);
  IdSlotHi_25 := INT_TO_UINT(TI.LocZone[43] + 64 * O.T.LocZone[43] + 2048 * O.RState[43]);
  IdSlotHi_26 := INT_TO_UINT(TI.LocZone[44] + 64 * O.T.LocZone[44] + 2048 * O.RState[44]);
  IdSlotHi_27 := INT_TO_UINT(TI.LocZone[45] + 64 * O.T.LocZone[45] + 2048 * O.RState[45]);
  IdSlotHi_28 := INT_TO_UINT(TI.LocZone[46] + 64 * O.T.LocZone[46] + 2048 * O.RState[46]);
  IdSlotHi_29 := INT_TO_UINT(TI.LocZone[47] + 64 * O.T.LocZone[47] + 2048 * O.RState[47]);
  IdSlotHi_30 := INT_TO_UINT(TI.LocZone[48] + 64 * O.T.LocZone[48] + 2048 * O.RState[48]);
  IdSlotHi_31 := INT_TO_UINT(TI.LocZone[49] + 64 * O.T.LocZone[49] + 2048 * O.RState[49]);
  IdSlotHi_32 := INT_TO_UINT(TI.LocZone[50] + 64 * O.T.LocZone[50] + 2048 * O.RState[50]);
  IdSlotHi_33 := INT_TO_UINT(TI.LocZone[51] + 64 * O.T.LocZone[51] + 2048 * O.RState[51]);
  IdSlotHi_34 := INT_TO_UINT(TI.LocZone[52] + 64 * O.T.LocZone[52] + 2048 * O.RState[52]);
  IdSlotHi_35 := INT_TO_UINT(TI.LocZone[53] + 64 * O.T.LocZone[53] + 2048 * O.RState[53]);
  IdSlotHi_36 := INT_TO_UINT(TI.LocZone[54] + 64 * O.T.LocZone[54] + 2048 * O.RState[54]);
  IdSlotHi_37 := INT_TO_UINT(TI.LocZone[55] + 64 * O.T.LocZone[55] + 2048 * O.RState[55]);
  IdSlotHi_38 := INT_TO_UINT(TI.LocZone[56] + 64 * O.T.LocZone[56] + 2048 * O.RState[56]);
  IdSlotHi_39 := INT_TO_UINT(TI.LocZone[57] + 64 * O.T.LocZone[57] + 2048 * O.RState[57]);
  IdSlotHi_40 := INT_TO_UINT(TI.LocZone[58] + 64 * O.T.LocZone[58] + 2048 * O.RState[58]);
  IdSlotHi_41 := INT_TO_UINT(TI.LocZone[59] + 64 * O.T.LocZone[59] + 2048 * O.RState[59]);
  IdSlotHi_42 := INT_TO_UINT(TI.LocZone[60] + 64 * O.T.LocZone[60] + 2048 * O.RState[60]);
  IdSlotHi_43 := INT_TO_UINT(TI.LocZone[61] + 64 * O.T.LocZone[61] + 2048 * O.RState[61]);
  IdSlotHi_44 := INT_TO_UINT(TI.LocZone[62] + 64 * O.T.LocZone[62] + 2048 * O.RState[62]);
  IdSlotHi_45 := INT_TO_UINT(TI.LocZone[63] + 64 * O.T.LocZone[63] + 2048 * O.RState[63]);
  IdSlotHi_46 := INT_TO_UINT(TI.LocZone[64] + 64 * O.T.LocZone[64] + 2048 * O.RState[64]);
  IF TRUE THEN
    PStopState_1 := INT_TO_UINT(PsState); PStopAck_1 := INT_TO_UINT(PsAck); PStopRefused_1 := INT_TO_UINT(PsRefused);
    PStopInFlight_1 := INT_TO_UINT(PsMask); PStopHeldOrders_1 := INT_TO_UINT(PsHeld);
    PStopWet_1 := BOOL_TO_UINT(PStopWetHeld) + 2 * BOOL_TO_UINT(PStopWetFree);
  END_IF;
  AckVal := Req_1;
  Ack_1 := Req_1;
  BlockEcho_1 := INT_TO_UINT(Blk);
  SafeLatched_1 := SafeLatched;
  ClockFault_1 := ClockFault;
  TickEcho_1 := Tick;
END_IF;
(* ---------------- wet line: plan P statements, external dosing (phase C1) ---------------- *)


IF W_Req <> W_Ack THEN
  IF W_Configured = 0 THEN
    (* The recipe download is latched with the first transaction; later configuration words are only echoed. *)
    W_NLines := UINT_TO_INT(W_CfgLines);
    FOR W_K := 1 TO 4 DO
      W_L1.Steps[W_K] := WORD_TO_INT(SHR(UINT_TO_WORD(W_CfgSteps1), 4 * (W_K - 1)) AND WORD#16#F);
      W_L2.Steps[W_K] := WORD_TO_INT(SHR(UINT_TO_WORD(W_CfgSteps2), 4 * (W_K - 1)) AND WORD#16#F);
    END_FOR;
    W_L1.Line := 1; W_L2.Line := 2;
    W_L1.StartS := LINT_TO_LREAL(W_CfgStart1) * 9.094947017729282E-13;
    W_L2.StartS := LINT_TO_LREAL(W_CfgStart2) * 9.094947017729282E-13;
    W_A1.Arm(Purge := W_CfgPurge <> 0); W_B1.Arm(Purge := W_CfgPurge <> 0);
    W_A2.Arm(Purge := W_CfgPurge <> 0); W_B2.Arm(Purge := W_CfgPurge <> 0);
    IF W_NLines < 1 OR W_NLines > 2 THEN W_SafeLatched := 1; W_FaultCode := 3; END_IF;
    W_LinesEcho := W_CfgLines; W_PurgeEcho := W_CfgPurge; W_StepsEcho1 := W_CfgSteps1; W_StepsEcho2 := W_CfgSteps2;
    W_Configured := 1;
  ELSIF W_SimTick <> W_LastTick + 1 THEN
    (* A missing or repeated simulated tick latches the safe state; it is never re-synchronised silently. *)
    W_SafeLatched := 1; W_FaultCode := 1;
  END_IF;
  W_LastTick := W_SimTick;
  W_L1.NTrans := 0; W_L2.NTrans := 0;

  IF W_SafeLatched = 0 THEN
    W_Now := LINT_TO_LREAL(W_SimTick) * 0.1;
    W_X[1] := LINT_TO_LREAL(W_M1Mix) * 9.094947017729282E-13;
    W_X[2] := LINT_TO_LREAL(W_M1Reactor) * 9.094947017729282E-13;
    W_X[3] := LINT_TO_LREAL(W_M1Buffer) * 9.094947017729282E-13;
    W_X[4] := LINT_TO_LREAL(W_M1F1) * 9.094947017729282E-13;
    W_X[5] := LINT_TO_LREAL(W_M1F2) * 9.094947017729282E-13;
    W_X[6] := LINT_TO_LREAL(W_M1Receiver) * 9.094947017729282E-13;
    W_X[7] := LINT_TO_LREAL(W_M1HeadA) * 9.094947017729282E-13;
    W_X[8] := LINT_TO_LREAL(W_M1HeadB) * 9.094947017729282E-13;
    W_X[9] := LINT_TO_LREAL(W_M2Mix) * 9.094947017729282E-13;
    W_X[10] := LINT_TO_LREAL(W_M2Reactor) * 9.094947017729282E-13;
    W_X[11] := LINT_TO_LREAL(W_M2Buffer) * 9.094947017729282E-13;
    W_X[12] := LINT_TO_LREAL(W_M2F1) * 9.094947017729282E-13;
    W_X[13] := LINT_TO_LREAL(W_M2F2) * 9.094947017729282E-13;
    W_X[14] := LINT_TO_LREAL(W_M2Receiver) * 9.094947017729282E-13;
    W_X[15] := LINT_TO_LREAL(W_M2HeadA) * 9.094947017729282E-13;
    W_X[16] := LINT_TO_LREAL(W_M2HeadB) * 9.094947017729282E-13;
    W_X[17] := LINT_TO_LREAL(W_MT1) * 9.094947017729282E-13;
    W_X[18] := LINT_TO_LREAL(W_MT2) * 9.094947017729282E-13;
    W_X[19] := LINT_TO_LREAL(W_MHot) * 9.094947017729282E-13;
    W_X[20] := LINT_TO_LREAL(W_MCold) * 9.094947017729282E-13;

    (* Per-batch filling: a line's next batch waits until its released batch is filled down to the receiver heel. *)
    W_Drained1 := W_A1.State <= 1 AND W_B1.State <= 1 AND NOT W_L1.DOpen AND W_X[6] < 0.74775 + 1.0 + 0.25;
    W_Drained2 := W_A2.State <= 1 AND W_B2.State <= 1 AND NOT W_L2.DOpen AND W_X[14] < 0.74775 + 1.0 + 0.25;
    W_Hold1 := FALSE;  (* C1 external dosing: no per-batch downstream hold, as RecipePLC in the coupled cycle *)
    W_Hold2 := FALSE;
    (* W3b release hold: a line's later batch waits at cool -> release until its receiver has drained to the declared
       heel; the grant states are those of the previous scan (the grant blocks are called after the recipe scans). *)
    W_RDrained1 := NOT W_L1.DOpen AND W_GA1.State <> 2 AND W_GA1.State <> 4 AND W_X[6] < 0.74775 + 1.0 + 0.25;
    W_RDrained2 := NOT W_L2.DOpen AND W_GB2.State <> 2 AND W_GB2.State <> 4 AND W_X[14] < 0.74775 + 1.0 + 0.25;
    W_RHold1 := W_L1.Released > 0 AND NOT W_RDrained1;
    W_RHold2 := W_L2.Released > 0 AND NOT W_RDrained2;
    W_PHold := TRUE AND (PsState = 1 OR PsState = 2);  (* W5 planned stop: no charge, CIP start or release *)

    (* Shared supplies and utility skids. *)
    W_WaterPump := 0.8; W_StockPump := 0.8; W_HotPump := 0.8; W_ColdPump := 0.8;
    W_Th := W_X[19]; W_Tc := W_X[20];
    IF W_Th < 347.15 THEN W_HotSource := 1.0; ELSIF W_Th > 349.15 THEN W_HotSource := 0.0; END_IF;
    IF W_Tc > 294.15 THEN W_ColdSource := 1.0; ELSIF W_Tc < 292.15 THEN W_ColdSource := 0.0; END_IF;

    W_L1.Scan(W_Now := W_Now, MixKg := W_X[1], ReactorKg := W_X[2], BufferKg := W_X[3], Fraction1 := W_X[4], Fraction2 := W_X[5],
            ReceiverKg := W_X[6], ReactorK := W_X[17], DownstreamHold := W_Hold1,
            PStopHold := W_PHold, ReleaseHold := W_RHold1, ReleaseHoldMode := TRUE);
    IF W_NLines = 2 THEN
      W_L2.Scan(W_Now := W_Now, MixKg := W_X[9], ReactorKg := W_X[10], BufferKg := W_X[11], Fraction1 := W_X[12], Fraction2 := W_X[13],
              ReceiverKg := W_X[14], ReactorK := W_X[18], DownstreamHold := W_Hold2,
              PStopHold := W_PHold, ReleaseHold := W_RHold2, ReleaseHoldMode := TRUE);
    END_IF;

    IF FALSE THEN  (* C1 external dosing: the dry fillers command the heads; sequencers do not run *)
    (* Dosing heads: a batch goes to filling only once all of it is in the receiver. Lane A is scanned before B. *)
    W_Open1 := W_L1.Released > 0 AND W_L1.Phase <> 8 AND NOT W_L1.DOpen;
    IF W_A1.Index(W_Now := W_Now) AND W_Open1 THEN
      IF W_X[6] >= 0.74775 + 1.0 * INT_TO_LREAL(SEL(W_B1.State = 2, 0, 1) + 1) + 0.25 THEN W_A1.Open(W_Now := W_Now, Total := W_X[7], Tick := W_SimTick); END_IF;
    END_IF;
    W_A1.Run(W_Now := W_Now, Total := W_X[7]);
    IF W_B1.Index(W_Now := W_Now) AND W_Open1 THEN
      IF W_X[6] >= 0.74775 + 1.0 * INT_TO_LREAL(SEL(W_A1.State = 2, 0, 1) + 1) + 0.25 THEN W_B1.Open(W_Now := W_Now, Total := W_X[8], Tick := W_SimTick); END_IF;
    END_IF;
    W_B1.Run(W_Now := W_Now, Total := W_X[8]);
    IF W_NLines = 2 THEN
      W_Open2 := W_L2.Released > 0 AND W_L2.Phase <> 8 AND NOT W_L2.DOpen;
      IF W_A2.Index(W_Now := W_Now) AND W_Open2 THEN
        IF W_X[14] >= 0.74775 + 1.0 * INT_TO_LREAL(SEL(W_B2.State = 2, 0, 1) + 1) + 0.25 THEN W_A2.Open(W_Now := W_Now, Total := W_X[15], Tick := W_SimTick); END_IF;
      END_IF;
      W_A2.Run(W_Now := W_Now, Total := W_X[15]);
      IF W_B2.Index(W_Now := W_Now) AND W_Open2 THEN
        IF W_X[14] >= 0.74775 + 1.0 * INT_TO_LREAL(SEL(W_A2.State = 2, 0, 1) + 1) + 0.25 THEN W_B2.Open(W_Now := W_Now, Total := W_X[16], Tick := W_SimTick); END_IF;
      END_IF;
      W_B2.Run(W_Now := W_Now, Total := W_X[16]);
    END_IF;
    END_IF;

    (* Gate C dose coupling: lane A from line 1 head A, lane B from line 2 head B; one head per line. *)
    W_LineOpen1 := W_L1.Released > 0 AND W_L1.Phase <> 8 AND NOT W_L1.DOpen;
    W_LineOpen2 := W_L2.Released > 0 AND W_L2.Phase <> 8 AND NOT W_L2.DOpen;
    W_GA1(Request := FA.CFeed, LineOpen := W_LineOpen1, OtherDosing := FALSE, Now := W_Now, Total := W_X[7], ReceiverKg := W_X[6], Tick := W_SimTick);
    C_inActive := WORD_TO_UINT(UINT_TO_WORD(C_inFlags) AND WORD#1);
    C_inIndexed := WORD_TO_UINT(SHR(UINT_TO_WORD(C_inFlags), 1) AND WORD#1);
    C_inHome := WORD_TO_UINT(SHR(UINT_TO_WORD(C_inFlags), 2) AND WORD#1);
    C_Valid := W_FaultCode = 0 AND NOT W_L1.Overflow AND NOT W_L2.Overflow AND C_inEcho = W_Req AND C_inActive = 1 AND C_inFlags <= 7
        AND C_inUp <= 1 AND C_inHigh <= 1 AND C_inAvailable <= 1 AND C_inLow <= 1
        AND C_inFault <= 1 AND C_inQuiet <= 1 AND C_inClear <= 1;
    C_Collector(Enabled := C_inFlags <> 0, Valid := C_Valid, CupG := C_inCupG, DrawG := C_inDrawG,
      AtFill := C_inIndexed = 1, AtHome := C_inHome = 1, Raised := C_inUp = 1,
      CupHigh := C_inHigh = 1, WasteFree := C_inAvailable = 1,
      CupLow := C_inLow = 1, PumpFault := C_inFault = 1,
      HeadQuiet := C_inQuiet = 1, StationFree := C_inClear = 1 AND NOT FB.CFeed AND NOT FB.CNozzle,
      ProductionOK := W_LineOpen1 AND W_LineOpen2 AND W_X[14] >= 1.99775 AND NOT W_L2.Overflow,
      Held := W_PHold, HeadState := W_GB2.State, TotalKg := W_X[16]);
    C_Allow := C_Collector.Permit AND C_Valid AND C_inHome = 1 AND C_inIndexed = 0;
    C_Dry := FB.CFeed AND C_Allow;
    C_Fill := C_Dry OR C_Collector.Dose;
    W_GB2(Request := C_Fill, LineOpen := W_LineOpen2, OtherDosing := FALSE, Now := W_Now, Total := W_X[16], ReceiverKg := W_X[14], Tick := W_SimTick);

    W_Drained1 := W_A1.State <= 1 AND W_B1.State <= 1 AND NOT W_L1.DOpen AND W_X[6] < 0.74775 + 1.0 + 0.25;
    W_Drained2 := W_A2.State <= 1 AND W_B2.State <= 1 AND NOT W_L2.DOpen AND W_X[14] < 0.74775 + 1.0 + 0.25;
    W_DoneNow := W_L1.Phase = 9 AND W_Drained1;
    IF W_NLines = 2 THEN W_DoneNow := W_DoneNow AND W_L2.Phase = 9 AND W_Drained2; END_IF;
    IF TRUE THEN  (* W5 planned stop: a line is held at wait (1), its release point (8) or done (10), no discharge open *)
      W_PHeld1 := 0; W_PHeld2 := 0;
      IF W_PHold AND NOT W_L1.DOpen AND W_GA1.State <> 2 AND W_GA1.State <> 4 AND (W_GA1.State <> 3 OR W_X[6] < 0.74775 + 1.0 + 0.25) THEN
        IF W_L1.Phase = 0 OR W_L1.Phase = 9 OR W_L1.PHeldNow THEN W_PHeld1 := W_L1.Phase + 1; END_IF;
      END_IF;
      IF W_PHold AND NOT W_L2.DOpen AND W_GB2.State <> 2 AND W_GB2.State <> 4 AND (W_GB2.State <> 3 OR W_X[14] < 0.74775 + 1.0 + 0.25) THEN
        IF W_L2.Phase = 0 OR W_L2.Phase = 9 OR W_L2.PHeldNow THEN W_PHeld2 := W_L2.Phase + 1; END_IF;
      END_IF;
      PStopWetHeld := W_PHeld1 <> 0 AND W_PHeld2 <> 0 AND
        (C_Collector.Phase = 0 OR (C_inHome = 1 AND C_inQuiet = 1 AND NOT C_Collector.Drain
          AND (C_Collector.Phase = 6 OR C_Collector.Phase = 7)));
      PStopWetFree := W_PHeld1 = 0 AND W_PHeld2 = 0;
    END_IF;
    IF W_L1.Overflow OR W_L2.Overflow THEN W_FaultCode := 2; END_IF;
  ELSE
    W_WaterPump := 0.0; W_StockPump := 0.0; W_HotPump := 0.0; W_ColdPump := 0.0; W_HotSource := 0.0; W_ColdSource := 0.0;
    W_L1.SetLine(OnWater := 0.0, OnStock := 0.0, OnRecirculate := 0.0, OnReactor := 0.0, OnHot := 0.0, OnCold := 0.0, OnBuffer := 0.0, OnWaste := 0.0);
    W_L2.SetLine(OnWater := 0.0, OnStock := 0.0, OnRecirculate := 0.0, OnReactor := 0.0, OnHot := 0.0, OnCold := 0.0, OnBuffer := 0.0, OnWaste := 0.0);
    W_L1.ToReceiver := 0.0; W_L2.ToReceiver := 0.0;
    W_A1.Fill := 0.0; W_B1.Fill := 0.0; W_GA1.Fill := 0.0; W_GB2.Fill := 0.0; W_A2.Fill := 0.0; W_B2.Fill := 0.0;
    W_DoneNow := FALSE;
  END_IF;

  (* Output image. *)
  W_QWaterPump := LREAL_TO_UINT(W_WaterPump * 1000.0); W_QStockPump := LREAL_TO_UINT(W_StockPump * 1000.0);
  W_QHotPump := LREAL_TO_UINT(W_HotPump * 1000.0); W_QColdPump := LREAL_TO_UINT(W_ColdPump * 1000.0);
  W_QHotSource := LREAL_TO_UINT(W_HotSource * 1000.0); W_QColdSource := LREAL_TO_UINT(W_ColdSource * 1000.0);
  W_Q1 := LREAL_TO_UINT(W_L1.WaterInlet * 1000.0); W_Q2 := LREAL_TO_UINT(W_L1.StockInlet * 1000.0);
  W_Q3 := LREAL_TO_UINT(W_L1.Recirculate * 1000.0); W_Q4 := LREAL_TO_UINT(W_L1.ToReactor * 1000.0);
  W_Q5 := LREAL_TO_UINT(W_L1.HotJacket * 1000.0); W_Q6 := LREAL_TO_UINT(W_L1.ColdJacket * 1000.0);
  W_Q7 := LREAL_TO_UINT(W_L1.ToBuffer * 1000.0); W_Q8 := LREAL_TO_UINT(W_L1.ToWaste * 1000.0);
  W_Q9 := LREAL_TO_UINT(W_L1.ToReceiver * 1000.0); W_Q10 := LREAL_TO_UINT(W_GA1.Fill * 1000.0); W_Q11 := LREAL_TO_UINT(W_B1.Fill * 1000.0);
  W_R1 := LREAL_TO_UINT(W_L2.WaterInlet * 1000.0); W_R2 := LREAL_TO_UINT(W_L2.StockInlet * 1000.0);
  W_R3 := LREAL_TO_UINT(W_L2.Recirculate * 1000.0); W_R4 := LREAL_TO_UINT(W_L2.ToReactor * 1000.0);
  W_R5 := LREAL_TO_UINT(W_L2.HotJacket * 1000.0); W_R6 := LREAL_TO_UINT(W_L2.ColdJacket * 1000.0);
  W_R7 := LREAL_TO_UINT(W_L2.ToBuffer * 1000.0); W_R8 := LREAL_TO_UINT(W_L2.ToWaste * 1000.0);
  W_R9 := LREAL_TO_UINT(W_L2.ToReceiver * 1000.0); W_R10 := LREAL_TO_UINT(W_A2.Fill * 1000.0); W_R11 := LREAL_TO_UINT(W_GB2.Fill * 1000.0);

  W_S1Phase := INT_TO_UINT(W_L1.Phase); W_S1Step := INT_TO_UINT(W_L1.StepNo); W_S1Released := INT_TO_UINT(W_L1.Released);
  W_S1Accepted := WORD_TO_UINT(W_L1.Accepted); W_S1Rinse := INT_TO_UINT(W_L1.Rinse); W_S1DOpen := BOOL_TO_UINT(W_L1.DOpen);
  W_S1DStalls := INT_TO_UINT(W_L1.DStalls); W_S1Hold := BOOL_TO_UINT(W_Hold1); W_S1NTrans := INT_TO_UINT(W_L1.NTrans);
  W_S1To1 := INT_TO_UINT(W_L1.TransTo[1]); W_S1St1 := INT_TO_UINT(W_L1.TransStep[1]); W_S1To2 := INT_TO_UINT(W_L1.TransTo[2]); W_S1St2 := INT_TO_UINT(W_L1.TransStep[2]);
  W_S1To3 := INT_TO_UINT(W_L1.TransTo[3]); W_S1St3 := INT_TO_UINT(W_L1.TransStep[3]); W_S1To4 := INT_TO_UINT(W_L1.TransTo[4]); W_S1St4 := INT_TO_UINT(W_L1.TransStep[4]);
  W_S1Charges := INT_TO_UINT(W_L1.Charges);
  W_S1AState := INT_TO_UINT(W_GA1.State); W_S1BState := INT_TO_UINT(W_B1.State); W_S1ADones := INT_TO_UINT(W_GA1.Dones); W_S1BDones := INT_TO_UINT(W_B1.Dones);
  W_S1APrimed := BOOL_TO_UINT(W_A1.Primed); W_S1BPrimed := BOOL_TO_UINT(W_B1.Primed);
  W_S2Phase := INT_TO_UINT(W_L2.Phase); W_S2Step := INT_TO_UINT(W_L2.StepNo); W_S2Released := INT_TO_UINT(W_L2.Released);
  W_S2Accepted := WORD_TO_UINT(W_L2.Accepted); W_S2Rinse := INT_TO_UINT(W_L2.Rinse); W_S2DOpen := BOOL_TO_UINT(W_L2.DOpen);
  W_S2DStalls := INT_TO_UINT(W_L2.DStalls); W_S2Hold := BOOL_TO_UINT(W_Hold2); W_S2NTrans := INT_TO_UINT(W_L2.NTrans);
  W_S2To1 := INT_TO_UINT(W_L2.TransTo[1]); W_S2St1 := INT_TO_UINT(W_L2.TransStep[1]); W_S2To2 := INT_TO_UINT(W_L2.TransTo[2]); W_S2St2 := INT_TO_UINT(W_L2.TransStep[2]);
  W_S2To3 := INT_TO_UINT(W_L2.TransTo[3]); W_S2St3 := INT_TO_UINT(W_L2.TransStep[3]); W_S2To4 := INT_TO_UINT(W_L2.TransTo[4]); W_S2St4 := INT_TO_UINT(W_L2.TransStep[4]);
  W_S2Charges := INT_TO_UINT(W_L2.Charges);
  W_S2AState := INT_TO_UINT(W_A2.State); W_S2BState := INT_TO_UINT(W_GB2.State); W_S2ADones := INT_TO_UINT(W_A2.Dones); W_S2BDones := INT_TO_UINT(W_GB2.Dones);
  W_S2APrimed := BOOL_TO_UINT(W_A2.Primed); W_S2BPrimed := BOOL_TO_UINT(W_B2.Primed);
  W_K1A := INT_TO_UINT(W_A1.LastKind); W_J1A := BOOL_TO_UINT(W_A1.LastRejected); W_O1A := INT_TO_UINT(W_A1.Opens);
  W_K1B := INT_TO_UINT(W_B1.LastKind); W_J1B := BOOL_TO_UINT(W_B1.LastRejected); W_O1B := INT_TO_UINT(W_B1.Opens);
  W_K2A := INT_TO_UINT(W_A2.LastKind); W_J2A := BOOL_TO_UINT(W_A2.LastRejected); W_O2A := INT_TO_UINT(W_A2.Opens);
  W_K2B := INT_TO_UINT(W_B2.LastKind); W_J2B := BOOL_TO_UINT(W_B2.LastRejected); W_O2B := INT_TO_UINT(W_B2.Opens);
  W_P1Share := LREAL_TO_LINT(W_L1.PlannedShare * 1099511627776.0); W_P1D := LREAL_TO_LINT(W_L1.HeelD * 1099511627776.0);
  W_P1B := LREAL_TO_LINT(W_L1.BatchB * 1099511627776.0); W_P1Target := LREAL_TO_LINT(W_L1.StockTarget * 1099511627776.0);
  W_P1HoldS := LREAL_TO_LINT(W_L1.HoldS * 1099511627776.0);
  W_P2Share := LREAL_TO_LINT(W_L2.PlannedShare * 1099511627776.0); W_P2D := LREAL_TO_LINT(W_L2.HeelD * 1099511627776.0);
  W_P2B := LREAL_TO_LINT(W_L2.BatchB * 1099511627776.0); W_P2Target := LREAL_TO_LINT(W_L2.StockTarget * 1099511627776.0);
  W_P2HoldS := LREAL_TO_LINT(W_L2.HoldS * 1099511627776.0);
  W_T1A := W_GA1.LastOpenTick; W_W1A := LREAL_TO_LINT(W_GA1.LastReportedKg * 1099511627776.0);
  W_T1B := W_B1.LastOpenTick; W_W1B := LREAL_TO_LINT(W_B1.LastReportedKg * 1099511627776.0);
  W_T2A := W_A2.LastOpenTick; W_W2A := LREAL_TO_LINT(W_A2.LastReportedKg * 1099511627776.0);
  W_T2B := W_GB2.LastOpenTick; W_W2B := LREAL_TO_LINT(W_GB2.LastReportedKg * 1099511627776.0);
  IF TRUE THEN  (* W3b release hold: appended words, written only when the plan declares the hold *)
    W_RQOn := 1;
    W_RQHold1 := BOOL_TO_UINT(W_RHold1); W_RQHold2 := BOOL_TO_UINT(W_RHold2);
    W_RQHeld1 := BOOL_TO_UINT(W_L1.RHeldNow); W_RQHeld2 := BOOL_TO_UINT(W_L2.RHeldNow);
    W_RQEp1 := INT_TO_UINT(W_L1.RHeldEpisodes); W_RQEp2 := INT_TO_UINT(W_L2.RHeldEpisodes);
    W_RQHeel1 := LREAL_TO_LINT(W_L1.RHeelKg * 1099511627776.0); W_RQHeel2 := LREAL_TO_LINT(W_L2.RHeelKg * 1099511627776.0);
  END_IF;
  IF TRUE THEN  (* W5 planned stop: appended words, written only when the plan declares the stop *)
    W_PQOn := 1; W_PQHeld1 := INT_TO_UINT(W_PHeld1); W_PQHeld2 := INT_TO_UINT(W_PHeld2); W_PQHold := BOOL_TO_UINT(W_PHold);
  END_IF;
  IF W_SafeLatched = 0 THEN
    C_outPhase := INT_TO_UINT(C_Collector.Phase);
    C_outMove := INT_TO_UINT(C_Collector.Move);
    C_outDose := BOOL_TO_UINT(C_Collector.Dose);
    C_outDrain := BOOL_TO_UINT(C_Collector.Drain);
    C_outPermit := BOOL_TO_UINT(C_Collector.Permit);
    C_outFailure := INT_TO_UINT(C_Collector.Failure);
    C_outDestination := INT_TO_UINT(C_Collector.Destination);
    C_outCupDoses := INT_TO_UINT(C_Collector.CupDoses);
    C_outBlocked := INT_TO_UINT(C_Collector.Blocked);
    C_outAge := INT_TO_UINT(C_Collector.Age);
    C_outEcho := C_inEcho;
    (* Head state is observed after arbitration. A waiting request
       owns no liquid. Preserve a package destination while the valve settles.
       A separate identity witness must verify its actual physical support. *)
    IF C_Allow AND (W_GB2.State = 2 OR W_GB2.State = 4) THEN C_outDestination := 2; END_IF;
  ELSE
    C_Allow := FALSE; C_outPhase := 9; C_outFailure := 16; C_outDestination := 0;
    C_outDose := 0; C_outDrain := 0; C_outPermit := 0; C_outMove := 0; C_outEcho := C_inEcho;
  END_IF;
  W_AllDone := BOOL_TO_UINT(W_DoneNow);
  W_ClockEcho := W_SimTick;
  W_Ack := W_Req;
END_IF;
END_PROGRAM

CONFIGURATION Config0
  RESOURCE Res0 ON PLC
    TASK MainTask(INTERVAL := T#10ms, PRIORITY := 1);
    PROGRAM Main WITH MainTask : PlantControl;
  END_RESOURCE
END_CONFIGURATION
