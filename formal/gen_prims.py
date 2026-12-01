#!/usr/bin/env python3
"""Copy SB_LUT4 and SB_CARRY verbatim from the pinned Yosys's ice40/cells_sim.v into
ice40_prims.v (specify blocks dropped: timing is not part of the formal model)."""
import os, re
here = os.path.dirname(os.path.abspath(__file__))
src = open(os.path.join(here, "../tools/oss-cad-suite/share/yosys/ice40/cells_sim.v")).read()
out = ["// SB_LUT4 and SB_CARRY copied verbatim from Yosys's ice40/cells_sim.v (OSS CAD Suite",
       "// 2026-11-01) by gen_prims.py; premise A2 of docs/research/t1_theorem.md. Do not edit.",
       "`define ICE40_DEFAULT_ASSIGNMENT_0"]
for name in ("SB_LUT4", "SB_CARRY"):
    m = re.search(r"^module %s\b.*?^endmodule" % name, src, re.S | re.M)
    out.append(re.sub(r"`ifdef ICE40_\w+\s*specify.*?endspecify\s*`endif\n?", "", m.group(0), flags=re.S))
open(os.path.join(here, "ice40_prims.v"), "w").write("\n".join(out) + "\n")
