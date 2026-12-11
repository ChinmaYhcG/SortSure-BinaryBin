# SortSure diagrams (11 Dec 2026)

Planning diagrams for the team. Design intent, not photos or proof of the prototype.
Drafted with an AI assistant (Claude) and reviewed by the team.

## 1. How SortSure works (one item)

Purple = ESP32, blue = Raspberry Pi. Fusion rules and stuck-item behaviour are still TBD.

```mermaid
flowchart LR
  A["1. Item put in open top<br/>Entry beam detects it"] --> B["2. Hand beam clear?<br/>If blocked: wait"]
  B --> C["3. Ring light on<br/>Weigh, metal check, height"]
  C --> D["4. ESP32 asks the Pi<br/>over UART link"]
  D --> E["5. Pi takes photo<br/>and classifies item"]
  E --> F["6. Pi combines photo<br/>with sensor readings<br/>Fusion rules: TBD"]
  F --> G["7. Pi replies:<br/>class + confidence"]
  G --> H{"8. Confident and<br/>sensors agree?"}
  H -- Yes --> I["9. Route to WET, DRY<br/>or METAL bin<br/>Mechanism: TBD"]
  H -- "No / Pi timeout" --> R["Residual bin<br/>Unsure, conflict,<br/>or Pi silent"]
  I --> J["10. Drop beam: item passed<br/>Door closes, ready again"]
  R --> J
  J -- "No drop in 4 s" --> S["Item stuck<br/>Planned: stop, alert operator<br/>Exact behaviour: TBD"]
  classDef esp fill:#E4D7F5,stroke:#6B4FA0,color:#1a1a1a
  classDef pi fill:#D6E6FA,stroke:#2F6DB5,color:#1a1a1a
  classDef out fill:#FFFFFF,stroke:#333333,color:#1a1a1a
  classDef stuck fill:#FFFFFF,stroke:#C0582E,color:#1a1a1a,stroke-width:2px
  class A,B,C,D,H,I,J esp
  class E,F,G pi
  class R out
  class S stuck
```

## 2. Roadmap (status on 11 Dec 2026)

Green = done, yellow = in progress, grey = planned, orange = decision needed. ★ = completed by Chinmay.

```mermaid
flowchart LR
  P1["1. Concept + simulation<br/>Done ★"] --> P2["2. Parts<br/>In progress ★<br/>Stepper PR42HS40-1504 due ~12 Dec"]
  P2 --> P3["3. Bench tests<br/>In progress ★<br/>Link done, sensors not"]
  D1["Decision needed<br/>Trapdoor or stepper chute?<br/>Due Fri 12 Dec"] --> P5
  CAD["CAD, parallel<br/>Stage 2 model done ★<br/>Stage 3: teammate"] -.-> D1
  P3 --> P5["5. Mechanism + dustbin<br/>Planned<br/>Lab from Mon 14 Dec"]
  P5 --> P4["4. Vision<br/>In progress ★<br/>Timing + training pipeline done<br/>Real photos need rig"]
  P5 --> P6["6. Integration + testing<br/>Planned"]
  P4 --> P6
  P6 --> P7["7. Stage 3 submission<br/>Planned<br/>Due 20 Dec, 11:59 PM"]
  D2["Decision needed<br/>Deck and video owners"] --> P7
  P7 --> P8["8. Stage 4 live panel<br/>Planned, if selected"]
  KI["KiCad, parallel<br/>In progress ★<br/>Power sheet done"] -.-> P7
  classDef done fill:#BFE3C0,stroke:#2E7D32,color:#1a1a1a
  classDef prog fill:#FFF1A8,stroke:#B59B00,color:#1a1a1a
  classDef plan fill:#E0E0E0,stroke:#757575,color:#1a1a1a
  classDef dec fill:#FFD3A6,stroke:#D9731A,color:#1a1a1a
  class P1 done
  class P2,P3,P4,CAD,KI prog
  class P5,P6,P7,P8 plan
  class D1,D2 dec
```
