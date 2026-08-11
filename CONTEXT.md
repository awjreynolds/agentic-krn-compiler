# Agentic KRN Compiler

This context defines the language for an inspectable compiler that derives a Key Route Network from governed highway and scheduled bus-service evidence.

## Language

**Key Route Network (KRN)**:
The selected network of in-scope A-road sections and B-road sections evidenced as carrying a Scheduled Local Bus Service, excluding the Strategic Road Network.
_Avoid_: all bus roads, major-road inventory, adopted network

**KRN Section**:
A continuous classified-road section with one inclusion result and the evidence supporting that result.
_Avoid_: route, scheme, corridor design

**Scheduled Local Bus Service**:
A publicly registered or published local bus service whose evidenced line of route traverses a road section.
_Avoid_: bus stop proximity, coach service, inferred bus route

**Strategic Road Network (SRN)**:
The nationally managed road network excluded from the KRN compiler's remit, including its motorways and designated trunk roads.
_Avoid_: every A road, major-road network

**Area Definition**:
The governed geographic scope and evidence configuration for one compilation.
_Avoid_: map viewport, bounding-box guess

**Evidence Snapshot**:
An immutable, attributable set of source records used by one compilation.
_Avoid_: live lookup, latest data

**Reviewable KRN**:
The fingerprinted compilation result containing included KRN Sections, explicit exclusions, evidence limitations and provenance for human inspection.
_Avoid_: adopted KRN, final transport plan, map layer

**Evidence Gap**:
An explicit result showing that available governed evidence cannot establish whether a candidate section satisfies the KRN rule.
_Avoid_: excluded section, assumed absence, compiler failure

**WECA Demonstrator**:
The experimental West of England compilation used to exercise and communicate the KRN compiler pattern.
_Avoid_: adopted WECA KRN, definitive regional network
