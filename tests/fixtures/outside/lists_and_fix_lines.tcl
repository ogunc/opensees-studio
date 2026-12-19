# Coordinates and tags from Tcl lists, supports from fixY, as the OpenSees examples
# PlanarShearWall.tcl and PortalFrame2d.tcl build them.
model basic -ndm 2 -ndf 3
set xs [list 0.0 4.0 {8.0}]
set heights {3.0 3.5}
lappend heights 3.0
set floors [llength $heights]
set tag 1
set y 0.0
for {set j 0} {$j <= $floors} {incr j} {
    foreach x $xs {
        node $tag $x $y
        incr tag
    }
    if {$j < $floors} {
        set y [expr $y + [lindex $heights $j]]
    }
}
fixY 0.0 1 1 1
geomTransf Linear 1
set last [lindex $xs end]
element elasticBeamColumn 1 1 4 0.01 2.0e11 1.0e-4 1
element elasticBeamColumn 2 4 7 0.01 2.0e11 1.0e-4 1
element elasticBeamColumn 3 7 10 0.01 2.0e11 1.0e-4 1
timeSeries Linear 1
pattern Plain 1 1 {
    load 10 [expr 10.0 * $last] 0.0 0.0
}
