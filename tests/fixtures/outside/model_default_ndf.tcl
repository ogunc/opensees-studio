# A 2D frame whose model command leaves -ndf out: OpenSees takes 3 (ndm (ndm + 1) / 2),
# as the verification script PortalFrame2d.tcl of the OpenSees repository does.
model Basic -ndm 2
node 1 0.0 0.0
node 2 0.0 3.0
fix 1 1 1 1
geomTransf Linear 1
element elasticBeamColumn 1 1 2 0.01 2.0e11 1.0e-4 1
timeSeries Linear 1
pattern Plain 1 1 {
    load 2 1000.0 0.0 0.0
}
