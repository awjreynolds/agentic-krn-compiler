# Agentic KRN Compiler

This context defines the language for an inspectable compiler that derives a Key Route Network from governed highway evidence.

## Language

**Key Route Network (KRN)**:
The selected network of in-scope non-SRN road sections whose strategic classification or evidenced current scheduled bus function qualifies them for highway-authority control and review.
_Avoid_: all roads, major-road inventory, adopted network

**KRN Section**:
A continuous road section with one inclusion result and the evidence supporting that result.
_Avoid_: route, scheme, corridor design

**Road Classification**:
The governed highway-authority or national classification attached to a road section. It describes the source road inventory but does not, by itself, determine whether a locally classified B, C or Unclassified Road performs a KRN function.
_Avoid_: KRN eligibility, road importance, bus-service status

**Bus-Qualified KRN Section**:
An in-scope non-SRN road section whose evidenced Current Scheduled Bus Service qualifies it for the KRN independently of its local Road Classification.
_Avoid_: road near a bus stop, inferred bus corridor, permanently bus-served road

**Current Scheduled Bus Service**:
A publicly available fixed-route bus service whose published timetable is valid on the compilation's Service Date and whose evidenced line of route traverses a road section.
Its frequency is not part of this classification: the question is whether a qualifying scheduled service exists on that date.
_Avoid_: frequency threshold, real-time vehicle observation, bus stop proximity, demand-responsive journey, permanent service claim, inferred bus route

**Service Date**:
The declared date for which a compilation tests whether published scheduled bus services are current. Bus-service results are statements about this date, not permanent properties of roads.
_Avoid_: current forever, map viewing date, live vehicle time

**C Road**:
A locally classified, nationally unnumbered road. It is distinct from an Unclassified Road, and its classification alone does not determine KRN eligibility.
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
