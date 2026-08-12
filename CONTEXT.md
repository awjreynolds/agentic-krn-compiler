# Agentic KRN Compiler

This context defines the language for an inspectable compiler that derives a Key Route Network from governed highway evidence.

## Language

**Key Route Network (KRN)**:
The selected network of in-scope A-road, B-road and C-road sections, excluding the Strategic Road Network.
_Avoid_: all roads, major-road inventory, adopted network

**KRN Section**:
A continuous classified-road section with one inclusion result and the evidence supporting that result.
_Avoid_: route, scheme, corridor design

**Scheduled Local Bus Service**:
A publicly registered or published local bus service whose evidenced line of route traverses a road section.
_Avoid_: bus stop proximity, coach service, inferred bus route

**C Road**:
A locally classified, nationally unnumbered road admitted to the KRN. It is distinct from an Unclassified Road.
_Avoid_: unclassified road, every minor road

**Strategic Road Network (SRN)**:
The nationally managed road network excluded from the KRN compiler's remit, including its motorways and designated trunk roads.
_Avoid_: every A road, major-road network

**Major Road Network (MRN)**:
The nationally recognised network of economically important local-authority roads. An MRN section remains eligible for the KRN when it is not part of the SRN.
_Avoid_: Strategic Road Network, every A road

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

**West of England Demonstrator Area**:
The governed union of Bath and North East Somerset, Bristol, South Gloucestershire and North Somerset used by the demonstrator. Its boundary is the hard spatial limit for every KRN Section.
_Avoid_: three-authority WECA area, map viewport, bounding-box extent

**West of England Demonstrator**:
The experimental compilation for the West of England Demonstrator Area used to exercise and communicate the KRN compiler pattern.
_Avoid_: adopted regional KRN, definitive regional network
