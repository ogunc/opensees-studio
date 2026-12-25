# Results changes

Every change to the numbers OpenSees Studio produces for its own examples, with
the value before and after. `tools/results_snapshot.py` pins a fingerprint of
each example case in `tests/data/results_snapshots.json` (largest displacement
per DOF, reaction sums, largest element force, norms, periods, step counts) and
CI fails when one moves by more than 1e-5 relative. A fix that changes results
on purpose is pinned with

```bash
python tools/results_snapshot.py --write --reason "what changed and why"
```

which appends the table below and is announced under **Results changed** in
`CHANGELOG.md`. An entry here is what to re-check in your own models.

Changes that predate the snapshots (before 0.0.57) are described in the
CHANGELOG only.

## 2026-11-13: SRSS response spectra: repeated modes aligned with the excitation (basis- and platform-independent)

| Example | Case | Quantity | Before | After |
|---|---|---|---|---|
| space_frame_3d | 4 | disp_max | [0.0138292, 0.0023943, 7.65388e-05] | [0.0140349, 1.4791e-15, 6.88994e-05] |
| space_frame_3d | 4 | force_max | 97117.3 | 98558.6 |
| space_frame_3d | 4 | reaction_max | [36784.5, 6345.59, 41512.3, 16794, 97117.3, 1.87229e-09] | [37327.8, 3.51477e-09, 37368.3, 9.0278e-09, 98558.6, 2.14695e-09] |

## 2026-11-13: rc_frame_earthquake: Rayleigh damping on the committed stiffness (rayleigh_beta_k_comm), as the Tcl reference, instead of the current tangent; the run now covers all 400 steps instead of stalling at step 98

| Example | Case | Quantity | Before | After |
|---|---|---|---|---|
| rc_frame_earthquake | 1 | final_disp_max | [1.27482, 0.0471874, 0.0070795] | [0.121485, 0.0217348, 0.000784245] |
| rc_frame_earthquake | 1 | final_disp_norm | 1.80358 | 0.174384 |
| rc_frame_earthquake | 1 | n_steps | 98 | 400 |
| rc_frame_earthquake | 1 | peak_disp_max | [1.27482, 0.0471874, 0.0070795] | [1.64423, 0.0939533, 0.00802416] |
| rc_frame_earthquake | 1 | peak_disp_norm | 7.17385 | 18.8187 |
| rc_frame_earthquake | 1 | peak_force_max | 5165.87 | 5188.52 |
| rc_frame_earthquake | 1 | peak_force_norm | 52117.8 | 116827 |
| rc_frame_earthquake | 1 | time_final | 0.98 | 4 |

## 2026-11-13: mode-1 Rayleigh damping (rayleigh_mode1_damping) applied to the committed stiffness, as the Tcl idiom rayleigh 0 0 0 2*zeta/omega1, instead of the current tangent; ex4_portal2d_inelastic_fiber_section now covers all 1000 steps instead of stopping at step 37

| Example | Case | Quantity | Before | After |
|---|---|---|---|---|
| ex2c_canti2d_inelastic_fiber_section | 3 | final_disp_max | [0.199038, 0.0892168, 0.000693452] | [0.199125, 0.0892164, 0.000693755] |
| ex2c_canti2d_inelastic_fiber_section | 3 | final_disp_norm | 0.21812 | 0.218199 |
| ex2c_canti2d_inelastic_fiber_section | 3 | peak_disp_max | [0.594721, 0.0892168, 0.00206077] | [0.594637, 0.0892164, 0.00206048] |
| ex2c_canti2d_inelastic_fiber_section | 3 | peak_disp_norm | 5.65802 | 5.65757 |
| ex2c_canti2d_inelastic_fiber_section | 3 | peak_force_max | 30628.9 | 30624.7 |
| ex2c_canti2d_inelastic_fiber_section | 3 | peak_force_norm | 271803 | 271778 |
| ex3_canti2d_inelastic_fiber_section | 3 | peak_disp_max | [0.402587, 0.0733618, 0.00139713] | [0.40257, 0.0733612, 0.00139707] |
| ex3_canti2d_inelastic_fiber_section | 3 | peak_disp_norm | 4.45677 | 4.45662 |
| ex3_canti2d_inelastic_fiber_section | 3 | peak_force_max | 28827.7 | 28826.3 |
| ex3_canti2d_inelastic_fiber_section | 3 | peak_force_norm | 289381 | 289369 |
| ex4_portal2d_inelastic_fiber_section | 3 | final_disp_max | [1.49039, 0.00905251, 0.00158789] | [0.378417, 0.0383472, 0.0011438] |
| ex4_portal2d_inelastic_fiber_section | 3 | final_disp_norm | 2.10666 | 0.536297 |
| ex4_portal2d_inelastic_fiber_section | 3 | n_steps | 37 | 1000 |
| ex4_portal2d_inelastic_fiber_section | 3 | peak_disp_max | [1.52205, 0.0471922, 0.0016006] | [2.29176, 0.0799158, 0.00174551] |
| ex4_portal2d_inelastic_fiber_section | 3 | peak_disp_norm | 8.0974 | 29.6574 |
| ex4_portal2d_inelastic_fiber_section | 3 | peak_force_max | 112228 | 112607 |
| ex4_portal2d_inelastic_fiber_section | 3 | peak_force_norm | 1.00556e+06 | 3.05097e+06 |
| ex4_portal2d_inelastic_fiber_section | 3 | time_final | 0.37 | 10 |
| ex4_portal2d_inelastic_section | 3 | final_disp_max | [0.60892, 0.0852234, 0.00243956] | [0.607367, 0.0852164, 0.00243866] |
| ex4_portal2d_inelastic_section | 3 | final_disp_norm | 0.868311 | 0.866133 |
| ex4_portal2d_inelastic_section | 3 | peak_disp_max | [2.36725, 0.102047, 0.00304298] | [2.36568, 0.102039, 0.00304208] |
| ex4_portal2d_inelastic_section | 3 | peak_disp_norm | 31.767 | 31.735 |
| ex4_portal2d_inelastic_section | 3 | peak_force_max | 132561 | 135138 |
| ex4_portal2d_inelastic_section | 3 | peak_force_norm | 3.03968e+06 | 3.03962e+06 |

## 2026-12-10: Telecom tower example: default tower sections have no shear areas, and a skewed pinned brace end is released inside the element instead of by a penalty spring (the legs' spin was ill-conditioned; results differed between CI runners)

| Example | Case | Quantity | Before | After |
|---|---|---|---|---|
| tower_lattice_30m | 1 | disp_max | [0.000482135, 0.000556721, 0.000347985, 4.58814e-05, 3.97345e-05, 6.25318e-10] | [0.00048189, 0.000556438, 0.000347978, 4.58796e-05, 3.97329e-05, 6.77412e-14] |
| tower_lattice_30m | 1 | disp_norm | 0.00250349 | 0.00250289 |
| tower_lattice_30m | 1 | force_max | 8003.44 | 8003.24 |
| tower_lattice_30m | 2 | disp_max | [0.000361163, 0.0702757, 0.00357443, 0.00392279, 0.00016953, 0.000263458] | [0.000361026, 0.0702756, 0.00357441, 0.00392283, 0.000170005, 0.000263563] |
| tower_lattice_30m | 2 | reaction_sum | [3.26406e-13, -36164.7, -1.34692e-12, 2.5237e-05, -3.80144e-05, -3.72338e-05] | [-7.0665e-14, -36164.7, 4.50218e-12, 2.14883e-10, -9.93151e-10, -5.08274e-10] |
| tower_lattice_30m | 3 | disp_max | [0.0452866, 0.0261495, 0.00266708, 0.00143798, 0.00246605, 0.000197289] | [0.0452865, 0.0261494, 0.00266707, 0.00143804, 0.00246609, 0.000197402] |
| tower_lattice_30m | 3 | reaction_sum | [-24824, -14332.1, 9.27436e-12, -2.1018e-06, -2.74455e-05, -5.62996e-06] | [-24824, -14332.1, -3.87423e-12, 6.85512e-10, -1.30172e-11, -1.45797e-10] |
| tower_lattice_30m | 4 | disp_max | [0.0511436, 0.000273217, 0.0022635, 0.000128374, 0.00271926, 0.000224003] | [0.0511435, 0.000273117, 0.00226349, 0.000128734, 0.00271926, 0.000224157] |
| tower_lattice_30m | 4 | reaction_sum | [-29355.1, -4.94688e-13, -2.04636e-12, 7.38605e-06, -3.30984e-05, 9.47485e-07] | [-29355.1, -1.56661e-12, -5.79803e-12, 2.69143e-10, -3.17927e-10, -1.81985e-10] |
| tower_lattice_30m | 5 | disp_max | [0.000128314, 0.0249675, 0.00126992, 0.00139369, 6.02305e-05, 9.36014e-05] | [0.000128265, 0.0249675, 0.00126992, 0.0013937, 6.03993e-05, 9.36386e-05] |
| tower_lattice_30m | 6 | disp_max | [0.0160894, 0.00929038, 0.000947558, 0.000510885, 0.000876139, 7.00928e-05] | [0.0160894, 0.00929036, 0.000947554, 0.000510906, 0.00087615, 7.01328e-05] |
| tower_lattice_30m | 6 | reaction_sum | [-8819.45, -5091.91, 6.08891e-12, 3.40526e-06, -9.75979e-06, -1.66598e-06] | [-8819.45, -5091.91, -4.30589e-12, 7.20805e-13, 2.40109e-11, -2.38768e-10] |
| tower_lattice_30m | 7 | disp_max | [0.0181703, 9.70685e-05, 0.000804176, 4.56086e-05, 0.000966097, 7.95836e-05] | [0.0181702, 9.7033e-05, 0.000804173, 4.57365e-05, 0.000966097, 7.96385e-05] |
| tower_lattice_30m | 7 | reaction_sum | [-10429.3, -2.53242e-13, -5.57066e-12, 3.05995e-06, -1.22715e-05, 1.17106e-06] | [-10429.3, -3.09318e-13, 3.35376e-12, 3.21126e-11, -1.0634e-10, 1.64234e-10] |

## 2026-12-10: Pedestrian Bridge wizard: truss tubes turned with their wider side across the bridge (local axis 90°), as in the AASHTO Guide's Design Example; the verticals now bend about their strong axis in the U-frames.

| Example | Case | Quantity | Before | After |
|---|---|---|---|---|
| footbridge_72ft | 1 | disp_max | [0.00294452, 0.00224607, 0.016919, 0.00146481, 0.00223073, 0.00154277] | [0.00293957, 0.00229097, 0.01698, 0.00147432, 0.00223397, 0.00156124] |
| footbridge_72ft | 1 | disp_norm | 0.115557 | 0.115896 |
| footbridge_72ft | 1 | force_max | 130925 | 131439 |
| footbridge_72ft | 1 | force_norm | 929861 | 932554 |
| footbridge_72ft | 2 | disp_max | [0.00579943, 0.00653046, 0.0346924, 0.00426855, 0.0044449, 0.0030391] | [0.00579001, 0.00662731, 0.0348151, 0.00429048, 0.00444099, 0.00307482] |
| footbridge_72ft | 2 | disp_norm | 0.230808 | 0.23147 |
| footbridge_72ft | 2 | force_max | 257975 | 258980 |
| footbridge_72ft | 2 | force_norm | 1.83262e+06 | 1.83791e+06 |
| footbridge_72ft | 3 | disp_max | [0.0019226, 0.0101365, 0.0122418, 0.00522757, 0.00173041, 0.00135757] | [0.00191786, 0.00918924, 0.0122531, 0.00436927, 0.00172434, 0.00137801] |
| footbridge_72ft | 3 | disp_norm | 0.0766419 | 0.0732186 |
| footbridge_72ft | 3 | force_max | 101604 | 100858 |
| footbridge_72ft | 3 | force_norm | 569906 | 569770 |
| footbridge_72ft | 4 | disp_max | [0.00192241, 0.0101367, 0.012241, 0.00522746, 0.00173085, 0.00135865] | [0.00191765, 0.00918981, 0.0122521, 0.00436941, 0.00172186, 0.00137878] |
| footbridge_72ft | 4 | disp_norm | 0.0766391 | 0.0732151 |
| footbridge_72ft | 4 | force_max | 101583 | 100833 |
| footbridge_72ft | 4 | force_norm | 569881 | 569734 |
| footbridge_72ft | 5 | line_disp_max | [4.33618e-08, 1.64318e-07, 3.02905e-07, 1.42845e-07, 3.43633e-08, 4.49832e-08] | [4.33223e-08, 1.76562e-07, 2.97681e-07, 1.34569e-07, 3.40383e-08, 5.22874e-08] |
| footbridge_72ft | 5 | line_disp_norm | 7.16491e-06 | 7.17321e-06 |
| footbridge_72ft | 5 | line_force_max | 2.88368 | 2.90457 |
| footbridge_72ft | 5 | line_force_norm | 60.2943 | 60.5325 |
| footbridge_72ft | 5 | line_reaction_max | [0.655612, 0.09561, 0.818371, 2.90848e-15, 2.04056e-16, 7.86303e-16] | [0.647775, 0.0944672, 0.818488, 2.60013e-15, 2.03354e-16, 1.09082e-15] |
| footbridge_72ft | 5 | line_reaction_norm | 6.72639 | 6.69013 |
| footbridge_72ft | 6 | line_disp_max | [3.12311e-08, 2.22094e-07, 3.66998e-07, 1.91833e-07, 2.95214e-08, 5.92715e-08] | [3.11921e-08, 2.37051e-07, 3.51405e-07, 1.79663e-07, 2.65683e-08, 6.8159e-08] |
| footbridge_72ft | 6 | line_disp_norm | 7.04032e-06 | 7.01336e-06 |
| footbridge_72ft | 6 | line_force_max | 1.78222 | 1.79536 |
| footbridge_72ft | 6 | line_force_norm | 52.8794 | 53.0947 |
| footbridge_72ft | 6 | line_reaction_max | [0.00043549, 0.0212347, 0.5, 2.65951e-15, 2.96809e-16, 6.52581e-16] | [0.00087505, 0.0425627, 0.5, 1.76433e-15, 2.35922e-16, 1.13212e-15] |
| footbridge_72ft | 6 | line_reaction_norm | 4.06289 | 4.06375 |
| footbridge_72ft | 7 | line_disp_max | [4.33653e-08, 1.64301e-07, 3.02912e-07, 1.42845e-07, 3.43621e-08, 4.49831e-08] | [4.33265e-08, 1.76533e-07, 2.97689e-07, 1.34569e-07, 3.40374e-08, 5.22874e-08] |
| footbridge_72ft | 7 | line_disp_norm | 7.165e-06 | 7.17331e-06 |
| footbridge_72ft | 7 | line_force_max | 2.88368 | 2.90457 |
| footbridge_72ft | 7 | line_force_norm | 60.2963 | 60.5347 |
| footbridge_72ft | 7 | line_reaction_max | [0.655383, 0.0955767, 0.818371, 1.8902e-15, 1.66957e-16, 7.15851e-16] | [0.647497, 0.0944267, 0.818488, 1.65059e-15, 2.31249e-16, 7.45276e-16] |
| footbridge_72ft | 7 | line_reaction_norm | 6.72527 | 6.68884 |

## 2026-12-13: Ejemplo III (RNC-07 y NSCM): secciones de concreto del Concrete Section Wizard con su armado (gemela elástica con acero transformado), vigas giradas 90°, cargas de gravedad DEAD/LIVE/ROOF LIVE y combinaciones del código; el modal NSCM se reescala a 1.227 en X

| Example | Case | Quantity | Before | After |
|---|---|---|---|---|
| nscm_ejemplo_iii | 1 | disp_max | [0.00966843, 0.000543913, 8.58095e-05, 5.4604e-05, 0.0010268, 9.06521e-05] | [0.00972732, 0.000547225, 8.63321e-05, 5.49366e-05, 0.00103306, 9.12042e-05] |
| nscm_ejemplo_iii | 1 | disp_norm | 0.0414472 | 0.0416997 |
| nscm_ejemplo_iii | 2 | disp_max | [0.00966843, 0.000543913, 8.58095e-05, 5.4604e-05, 0.0010268, 9.06521e-05] | [0.00972732, 0.000547225, 8.63321e-05, 5.49366e-05, 0.00103306, 9.12042e-05] |
| nscm_ejemplo_iii | 2 | disp_norm | 0.0414472 | 0.0416997 |
| nscm_ejemplo_iii | 3 | disp_max | [0.000543913, 0.00795967, 0.000103951, 0.000801786, 5.72808e-05, 0.000108783] | [0.000547225, 0.00800815, 0.000104584, 0.00080667, 5.76297e-05, 0.000109445] |
| nscm_ejemplo_iii | 3 | disp_norm | 0.0332801 | 0.0334828 |
| nscm_ejemplo_iii | 4 | disp_max | [0.000543913, 0.00795967, 0.000103951, 0.000801786, 5.72808e-05, 0.000108783] | [0.000547225, 0.00800815, 0.000104584, 0.00080667, 5.76297e-05, 0.000109445] |
| nscm_ejemplo_iii | 4 | disp_norm | 0.0332801 | 0.0334828 |
| nscm_ejemplo_iii | 5 | periods | [0.402897, 0.361006, 0.256548, 0.11894, 0.109522, 0.0778592, 0.0604948, 0.0579999, 0.0411357, 0.0397592, 0.0393651, 0.0277503] | [0.404122, 0.362104, 0.257328, 0.119302, 0.109855, 0.0780959, 0.0606788, 0.0581762, 0.0412608, 0.0398801, 0.0394848, 0.0278347] |
| nscm_ejemplo_iii | 6 | disp_max | [0.00921454, 1.36966e-16, 8.24146e-05] | [0.00927102, 2.37585e-17, 8.29214e-05] |
| nscm_ejemplo_iii | 6 | disp_norm | 0.041169 | 0.0414214 |
| nscm_ejemplo_iii | 6 | force_max | 174830 | 174843 |
| nscm_ejemplo_iii | 6 | force_norm | 1.17172e+06 | 1.17181e+06 |
| nscm_ejemplo_iii | 6 | periods | [0.402897, 0.361006, 0.256548, 0.11894, 0.109522, 0.0778592, 0.0604948, 0.0579999, 0.0411357, 0.0397592, 0.0393651, 0.0277503] | [0.404122, 0.362104, 0.257328, 0.119302, 0.109855, 0.0780959, 0.0606788, 0.0581762, 0.0412608, 0.0398801, 0.0394848, 0.0278347] |
| nscm_ejemplo_iii | 6 | reaction_max | [240241, 4.07924e-09, 104403, 2.96697e-09, 174830, 6.00864e-09] | [240278, 2.8127e-09, 104407, 6.05185e-10, 174843, 3.29667e-09] |
| nscm_ejemplo_iii | 6 | reaction_norm | 732338 | 732472 |
| nscm_ejemplo_iii | 7 | disp_max | [5.96107e-16, 0.00726173, 9.90033e-05] | [1.52325e-16, 0.00730596, 9.96063e-05] |
| nscm_ejemplo_iii | 7 | disp_norm | 0.0328465 | 0.0330466 |
| nscm_ejemplo_iii | 7 | periods | [0.402897, 0.361006, 0.256548, 0.11894, 0.109522, 0.0778592, 0.0604948, 0.0579999, 0.0411357, 0.0397592, 0.0393651, 0.0277503] | [0.404122, 0.362104, 0.257328, 0.119302, 0.109855, 0.0780959, 0.0606788, 0.0581762, 0.0412608, 0.0398801, 0.0394848, 0.0278347] |
| nscm_ejemplo_iii | 7 | reaction_max | [6.45437e-09, 238191, 128729, 161130, 1.25903e-08, 1.47859e-07] | [2.79658e-09, 238172, 128729, 161130, 2.78564e-09, 3.30472e-08] |
| nscm_ejemplo_iii | 7 | reaction_norm | 724816 | 724782 |
| nscm_ejemplo_iii | 8 | (case) | False | True |
| nscm_ejemplo_iii | 9 | (case) | False | True |
| nscm_ejemplo_iii | 10 | (case) | False | True |
| rnc07_ejemplo_iii | 1 | disp_max | [0.0313072, 4.05165e-18, 0.000279305, 1.17292e-18, 0.00332917, 5.29394e-19] | [0.0314979, 1.95783e-17, 0.000281006, 3.18219e-18, 0.00334945, 3.15064e-18] |
| rnc07_ejemplo_iii | 1 | disp_norm | 0.140621 | 0.141477 |
| rnc07_ejemplo_iii | 2 | disp_max | [5.01421e-18, 0.0248259, 0.000338481, 0.00250576, 1.16819e-18, 8.41592e-19] | [2.35608e-18, 0.0249771, 0.000340543, 0.00252102, 7.33591e-19, 3.4149e-19] |
| rnc07_ejemplo_iii | 2 | disp_norm | 0.112663 | 0.113349 |
| rnc07_ejemplo_iii | 3 | disp_max | [0.0232113, 0.00249477, 0.000204511, 0.000250879, 0.00246469, 0.000415796] | [0.0233527, 0.00250997, 0.000205756, 0.000252407, 0.0024797, 0.000418328] |
| rnc07_ejemplo_iii | 3 | disp_norm | 0.0956236 | 0.096206 |
| rnc07_ejemplo_iii | 4 | disp_max | [0.0232113, 0.00249477, 0.000204511, 0.000250879, 0.00246469, 0.000415796] | [0.0233527, 0.00250997, 0.000205756, 0.000252407, 0.0024797, 0.000418328] |
| rnc07_ejemplo_iii | 4 | disp_norm | 0.0956236 | 0.096206 |
| rnc07_ejemplo_iii | 5 | disp_max | [0.00249477, 0.0197512, 0.000247651, 0.00199244, 0.000263184, 0.000498955] | [0.00250997, 0.0198715, 0.000249159, 0.00200458, 0.000264787, 0.000501994] |
| rnc07_ejemplo_iii | 5 | disp_norm | 0.077308 | 0.0777789 |
| rnc07_ejemplo_iii | 6 | disp_max | [0.00249477, 0.0197512, 0.000247651, 0.00199244, 0.000263184, 0.000498955] | [0.00250997, 0.0198715, 0.000249159, 0.00200458, 0.000264787, 0.000501994] |
| rnc07_ejemplo_iii | 6 | disp_norm | 0.077308 | 0.0777789 |
| rnc07_ejemplo_iii | 7 | periods | [0.41155, 0.368795, 0.262084, 0.121569, 0.111945, 0.0795802, 0.0619283, 0.0593693, 0.0421073, 0.0407444, 0.0403391, 0.0284371] | [0.412802, 0.369916, 0.262881, 0.121939, 0.112285, 0.0798222, 0.0621166, 0.0595498, 0.0422353, 0.0408683, 0.0404618, 0.0285236] |
| rnc07_ejemplo_iii | 8 | disp_max | [0.0173638, 1.89977e-16, 0.000155132] | [0.0174696, 2.93664e-16, 0.000156077] |
| rnc07_ejemplo_iii | 8 | disp_norm | 0.07761 | 0.0780827 |
| rnc07_ejemplo_iii | 8 | periods | [0.41155, 0.368795, 0.262084, 0.121569, 0.111945, 0.0795802, 0.0619283, 0.0593693, 0.0421073, 0.0407444, 0.0403391, 0.0284371] | [0.412802, 0.369916, 0.262881, 0.121939, 0.112285, 0.0798222, 0.0621166, 0.0595498, 0.0422353, 0.0408683, 0.0404618, 0.0285236] |
| rnc07_ejemplo_iii | 8 | reaction_max | [451517, 5.79618e-09, 196679, 4.17399e-09, 329780, 1.23975e-08] | [451528, 9.54459e-09, 196679, 6.44569e-09, 329780, 1.13155e-08] |
| rnc07_ejemplo_iii | 9 | disp_max | [1.88306e-16, 0.0138451, 0.00018855] | [3.48261e-16, 0.0139295, 0.000189698] |
| rnc07_ejemplo_iii | 9 | disp_norm | 0.062652 | 0.0630336 |
| rnc07_ejemplo_iii | 9 | periods | [0.41155, 0.368795, 0.262084, 0.121569, 0.111945, 0.0795802, 0.0619283, 0.0593693, 0.0421073, 0.0407444, 0.0403391, 0.0284371] | [0.412802, 0.369916, 0.262881, 0.121939, 0.112285, 0.0798222, 0.0621166, 0.0595498, 0.0422353, 0.0408683, 0.0404618, 0.0285236] |
| rnc07_ejemplo_iii | 9 | reaction_max | [5.93316e-09, 453330, 245365, 307537, 4.40207e-09, 7.64956e-09] | [9.62517e-09, 453339, 245365, 307537, 7.45612e-09, 2.91628e-08] |
| rnc07_ejemplo_iii | 10 | (case) | False | True |
| rnc07_ejemplo_iii | 11 | (case) | False | True |
| rnc07_ejemplo_iii | 12 | (case) | False | True |

## 2026-12-13: Ejemplo III (RNC-07 and NSCM): the roof live load is the 200 kg/m² the RNC-07 example states (was 100), so the NSCM roof seismic weight is 100.57 t (was 98.58 t) and its RS X scale factor 1.231 (was 1.227); both examples gain the RNC-07 wind of Managua (zone 1, R3, T3, closed) as WIND ±X / ±Y.

| Example | Case | Quantity | Before | After |
|---|---|---|---|---|
| nscm_ejemplo_iii | 1 | disp_max | [0.00972732, 0.000547225, 8.63321e-05, 5.49366e-05, 0.00103306, 9.12042e-05] | [0.00979752, 0.000551133, 8.70997e-05, 5.52908e-05, 0.00103981, 9.18555e-05] |
| nscm_ejemplo_iii | 1 | disp_norm | 0.0416997 | 0.0419739 |
| nscm_ejemplo_iii | 1 | force_max | 184019 | 184858 |
| nscm_ejemplo_iii | 1 | force_norm | 1.16459e+06 | 1.17218e+06 |
| nscm_ejemplo_iii | 1 | reaction_sum | [-665057, -4.54747e-13, -1.56545e-11, 4.30069e-10, -1.46199e+06, 332528] | [-667848, 6.82121e-13, 9.6825e-12, 2.95632e-10, -1.46864e+06, 333924] |
| nscm_ejemplo_iii | 2 | disp_max | [0.00972732, 0.000547225, 8.63321e-05, 5.49366e-05, 0.00103306, 9.12042e-05] | [0.00979752, 0.000551133, 8.70997e-05, 5.52908e-05, 0.00103981, 9.18555e-05] |
| nscm_ejemplo_iii | 2 | disp_norm | 0.0416997 | 0.0419739 |
| nscm_ejemplo_iii | 2 | force_max | 184019 | 184858 |
| nscm_ejemplo_iii | 2 | force_norm | 1.16459e+06 | 1.17218e+06 |
| nscm_ejemplo_iii | 2 | reaction_sum | [-665057, 2.27374e-13, 4.79788e-12, 1.44835e-10, -1.46199e+06, -332528] | [-667848, 2.27374e-13, -1.74075e-11, 1.02701e-10, -1.46864e+06, -333924] |
| nscm_ejemplo_iii | 3 | disp_max | [0.000547225, 0.00800815, 0.000104584, 0.00080667, 5.76297e-05, 0.000109445] | [0.000551133, 0.00806536, 0.000105516, 0.000811523, 5.79151e-05, 0.000110227] |
| nscm_ejemplo_iii | 3 | disp_norm | 0.0334828 | 0.033699 |
| nscm_ejemplo_iii | 3 | force_max | 175407 | 176192 |
| nscm_ejemplo_iii | 3 | force_norm | 1.21868e+06 | 1.22676e+06 |
| nscm_ejemplo_iii | 3 | reaction_sum | [3.52429e-12, -665057, 5.94537e-11, 1.33239e+06, 1.61917e-10, -399034] | [6.82121e-13, -667848, -2.38717e-12, 1.33833e+06, 2.54471e-11, -400709] |
| nscm_ejemplo_iii | 4 | disp_max | [0.000547225, 0.00800815, 0.000104584, 0.00080667, 5.76297e-05, 0.000109445] | [0.000551133, 0.00806536, 0.000105516, 0.000811523, 5.79151e-05, 0.000110227] |
| nscm_ejemplo_iii | 4 | disp_norm | 0.0334828 | 0.033699 |
| nscm_ejemplo_iii | 4 | force_max | 175407 | 176192 |
| nscm_ejemplo_iii | 4 | force_norm | 1.21868e+06 | 1.22676e+06 |
| nscm_ejemplo_iii | 4 | reaction_sum | [2.84217e-12, -665057, 1.67098e-11, 1.33239e+06, -3.27909e-10, 399034] | [-3.75167e-12, -667848, 1.69214e-11, 1.33833e+06, -2.23711e-10, 400709] |
| nscm_ejemplo_iii | 5 | periods | [0.404122, 0.362104, 0.257328, 0.119302, 0.109855, 0.0780959, 0.0606788, 0.0581762, 0.0412608, 0.0398801, 0.0394848, 0.0278347] | [0.405921, 0.363673, 0.25844, 0.119733, 0.110249, 0.0783782, 0.0607776, 0.0582769, 0.0413318, 0.0398928, 0.039499, 0.0278444] |
| nscm_ejemplo_iii | 6 | disp_max | [0.00927102, 2.37585e-17, 8.29214e-05] | [0.00933588, 2.15616e-17, 8.36492e-05] |
| nscm_ejemplo_iii | 6 | disp_norm | 0.0414214 | 0.0416827 |
| nscm_ejemplo_iii | 6 | force_max | 174843 | 175592 |
| nscm_ejemplo_iii | 6 | force_norm | 1.17181e+06 | 1.17917e+06 |
| nscm_ejemplo_iii | 6 | periods | [0.404122, 0.362104, 0.257328, 0.119302, 0.109855, 0.0780959, 0.0606788, 0.0581762, 0.0412608, 0.0398801, 0.0394848, 0.0278347] | [0.405921, 0.363673, 0.25844, 0.119733, 0.110249, 0.0783782, 0.0607776, 0.0582769, 0.0413318, 0.0398928, 0.039499, 0.0278444] |
| nscm_ejemplo_iii | 6 | reaction_max | [240278, 2.8127e-09, 104407, 6.05185e-10, 174843, 3.29667e-09] | [240556, 3.26802e-09, 105188, 5.76719e-10, 175592, 3.55404e-09] |
| nscm_ejemplo_iii | 6 | reaction_norm | 732472 | 736202 |
| nscm_ejemplo_iii | 7 | disp_max | [1.52325e-16, 0.00730596, 9.96063e-05] | [8.03309e-17, 0.00735863, 0.000100511] |
| nscm_ejemplo_iii | 7 | disp_norm | 0.0330466 | 0.0332604 |
| nscm_ejemplo_iii | 7 | force_max | 161130 | 161839 |
| nscm_ejemplo_iii | 7 | force_norm | 1.21769e+06 | 1.22575e+06 |
| nscm_ejemplo_iii | 7 | periods | [0.404122, 0.362104, 0.257328, 0.119302, 0.109855, 0.0780959, 0.0606788, 0.0581762, 0.0412608, 0.0398801, 0.0394848, 0.0278347] | [0.405921, 0.363673, 0.25844, 0.119733, 0.110249, 0.0783782, 0.0607776, 0.0582769, 0.0413318, 0.0398928, 0.039499, 0.0278444] |
| nscm_ejemplo_iii | 7 | reaction_max | [2.79658e-09, 238172, 128729, 161130, 2.78564e-09, 3.30472e-08] | [3.19118e-09, 237738, 129719, 161839, 1.41541e-09, 1.63639e-08] |
| nscm_ejemplo_iii | 7 | reaction_norm | 724782 | 728568 |
| nscm_ejemplo_iii | 10 | disp_max | [8.24921e-21, 5.30465e-21, 4.35773e-05, 1.95084e-05, 3.36665e-05, 5.66594e-23] | [1.64984e-20, 1.06093e-20, 8.71546e-05, 3.90169e-05, 6.7333e-05, 1.13319e-22] |
| nscm_ejemplo_iii | 10 | disp_norm | 0.000112489 | 0.000224977 |
| nscm_ejemplo_iii | 10 | force_max | 31072.6 | 62145.1 |
| nscm_ejemplo_iii | 10 | force_norm | 133459 | 266918 |
| nscm_ejemplo_iii | 10 | reaction_sum | [4.54747e-13, 2.27374e-13, 117680, -1.28384e-12, 4.25228e-12, -2.01948e-28] | [9.09495e-13, 4.54747e-13, 235360, -2.56768e-12, 8.50457e-12, -4.03897e-28] |
| nscm_ejemplo_iii | 11 | (case) | False | True |
| nscm_ejemplo_iii | 12 | (case) | False | True |
| nscm_ejemplo_iii | 13 | (case) | False | True |
| nscm_ejemplo_iii | 14 | (case) | False | True |
| rnc07_ejemplo_iii | 12 | disp_max | [8.24921e-21, 5.30465e-21, 4.35773e-05, 1.95084e-05, 3.36665e-05, 5.66594e-23] | [1.64984e-20, 1.06093e-20, 8.71546e-05, 3.90169e-05, 6.7333e-05, 1.13319e-22] |
| rnc07_ejemplo_iii | 12 | disp_norm | 0.000112489 | 0.000224977 |
| rnc07_ejemplo_iii | 12 | force_max | 31072.6 | 62145.1 |
| rnc07_ejemplo_iii | 12 | force_norm | 133459 | 266918 |
| rnc07_ejemplo_iii | 12 | reaction_sum | [4.54747e-13, 2.27374e-13, 117680, -1.28384e-12, 4.25228e-12, -2.01948e-28] | [9.09495e-13, 4.54747e-13, 235360, -2.56768e-12, 8.50457e-12, -4.03897e-28] |
| rnc07_ejemplo_iii | 13 | (case) | False | True |
| rnc07_ejemplo_iii | 14 | (case) | False | True |
| rnc07_ejemplo_iii | 15 | (case) | False | True |
| rnc07_ejemplo_iii | 16 | (case) | False | True |

## 2026-12-14: Pedestals down to the footings' underside and the footings resized (top bars): the springs follow the plan

| Example | Case | Quantity | Before | After |
|---|---|---|---|---|
| rnc07_ejemplo_iii_fundacion | 1 | disp_max | [0.0411463, 2.93745e-09, 0.00257109, 1.45015e-05, 0.00420194, 7.57814e-15] | [0.0564903, 1.88653e-06, 0.00496233, 9.81259e-05, 0.00651854, 5.11234e-08] |
| rnc07_ejemplo_iii_fundacion | 1 | disp_norm | 0.191008 | 0.279311 |
| rnc07_ejemplo_iii_fundacion | 1 | force_max | 602366 | 680916 |
| rnc07_ejemplo_iii_fundacion | 1 | force_norm | 4.46641e+06 | 5.60182e+06 |
| rnc07_ejemplo_iii_fundacion | 2 | disp_max | [1.62137e-09, 0.0345002, 0.00298599, 0.00341688, 8.73511e-06, 5.79987e-15] | [3.19614e-07, 0.0486165, 0.00531348, 0.00592713, 5.78239e-05, 2.83523e-07] |
| rnc07_ejemplo_iii_fundacion | 2 | disp_norm | 0.160853 | 0.241567 |
| rnc07_ejemplo_iii_fundacion | 2 | force_max | 598000 | 764320 |
| rnc07_ejemplo_iii_fundacion | 2 | force_norm | 4.70317e+06 | 5.95438e+06 |
| rnc07_ejemplo_iii_fundacion | 3 | disp_max | [0.0302465, 0.00296728, 0.00173549, 0.000300874, 0.00309133, 0.000494546] | [0.0413893, 0.00391005, 0.00334957, 0.000502684, 0.00481209, 0.000651675] |
| rnc07_ejemplo_iii_fundacion | 3 | disp_norm | 0.129715 | 0.189604 |
| rnc07_ejemplo_iii_fundacion | 3 | force_max | 450952 | 483806 |
| rnc07_ejemplo_iii_fundacion | 3 | force_norm | 3.04218e+06 | 3.8112e+06 |
| rnc07_ejemplo_iii_fundacion | 3 | reaction_sum | [-1.52875e+06, 0, 0, 9.0506e-10, 5.50635e-08, 1.52875e+06] | [-1.52875e+06, 0, 5.82077e-11, -1.69707e-09, 4.95634e-08, 1.53084e+06] |
| rnc07_ejemplo_iii_fundacion | 4 | disp_max | [0.0302465, 0.00296728, 0.00173549, 0.000300874, 0.00309133, 0.000494546] | [0.0413893, 0.00391005, 0.00334957, 0.000502684, 0.00481209, 0.000651675] |
| rnc07_ejemplo_iii_fundacion | 4 | disp_norm | 0.129715 | 0.189604 |
| rnc07_ejemplo_iii_fundacion | 4 | force_max | 450952 | 483806 |
| rnc07_ejemplo_iii_fundacion | 4 | force_norm | 3.04218e+06 | 3.8112e+06 |
| rnc07_ejemplo_iii_fundacion | 4 | reaction_sum | [-1.52875e+06, 0, -5.82077e-11, 1.21252e-09, 3.25895e-08, -1.52875e+06] | [-1.52875e+06, 7.27596e-12, -5.82077e-11, 1.34479e-09, 3.1513e-09, -1.53084e+06] |
| rnc07_ejemplo_iii_fundacion | 5 | disp_max | [0.00296728, 0.0268483, 0.00204047, 0.00266125, 0.000309147, 0.000593456] | [0.00391005, 0.0375082, 0.0035866, 0.00460403, 0.000494493, 0.00078201] |
| rnc07_ejemplo_iii_fundacion | 5 | disp_norm | 0.109912 | 0.164833 |
| rnc07_ejemplo_iii_fundacion | 5 | force_max | 442310 | 544941 |
| rnc07_ejemplo_iii_fundacion | 5 | force_norm | 3.21198e+06 | 4.05977e+06 |
| rnc07_ejemplo_iii_fundacion | 5 | reaction_sum | [1.09139e-11, -1.52875e+06, 1.74623e-10, -2.36141e-08, 4.18103e-10, -1.8345e+06] | [3.63798e-12, -1.52875e+06, 2.32831e-10, -5.56465e-08, 4.27511e-10, -1.83701e+06] |
| rnc07_ejemplo_iii_fundacion | 6 | disp_max | [0.00296728, 0.0268483, 0.00204047, 0.00266125, 0.000309147, 0.000593456] | [0.00391005, 0.0375082, 0.0035866, 0.00460403, 0.000494493, 0.00078201] |
| rnc07_ejemplo_iii_fundacion | 6 | disp_norm | 0.109912 | 0.164833 |
| rnc07_ejemplo_iii_fundacion | 6 | force_max | 442310 | 544941 |
| rnc07_ejemplo_iii_fundacion | 6 | force_norm | 3.21198e+06 | 4.05977e+06 |
| rnc07_ejemplo_iii_fundacion | 6 | reaction_sum | [3.63798e-12, -1.52875e+06, 0, -1.40026e-08, -1.13345e-09, 1.8345e+06] | [-1.81899e-11, -1.52875e+06, 5.82077e-11, -7.75653e-08, -9.19463e-10, 1.83701e+06] |
| rnc07_ejemplo_iii_fundacion | 7 | periods | [0.480111, 0.440311, 0.29129, 0.134697, 0.123169, 0.0871234, 0.0675026, 0.0641443, 0.045362, 0.0424551, 0.0417847, 0.0294812] | [0.583311, 0.542055, 0.3482, 0.156848, 0.143563, 0.100481, 0.0747404, 0.0703208, 0.0498119, 0.0441703, 0.0432601, 0.0305385] |
| rnc07_ejemplo_iii_fundacion | 8 | disp_max | [0.0234345, 1.67326e-09, 0.00146257] | [0.0334438, 1.11518e-06, 0.00292635] |
| rnc07_ejemplo_iii_fundacion | 8 | disp_norm | 0.108589 | 0.16596 |
| rnc07_ejemplo_iii_fundacion | 8 | force_max | 350443 | 402509 |
| rnc07_ejemplo_iii_fundacion | 8 | force_norm | 2.56887e+06 | 3.35118e+06 |
| rnc07_ejemplo_iii_fundacion | 8 | periods | [0.480111, 0.440311, 0.29129, 0.134697, 0.123169, 0.0871234, 0.0675026, 0.0641443, 0.045362, 0.0424551, 0.0417847, 0.0294812] | [0.583311, 0.542055, 0.3482, 0.156848, 0.143563, 0.100481, 0.0747404, 0.0703208, 0.0498119, 0.0441703, 0.0432601, 0.0305385] |
| rnc07_ejemplo_iii_fundacion | 8 | reaction_max | [450420, 1673.26, 287409, 4.73224e-10, 2.05211e-09, 0.00431674] | [448501, 12102.3, 402509, 4.51846e-10, 5.39886e-09, 2.66412] |
| rnc07_ejemplo_iii_fundacion | 8 | reaction_norm | 1.14965e+06 | 1.28256e+06 |
| rnc07_ejemplo_iii_fundacion | 9 | disp_max | [9.25507e-10, 0.0196928, 0.00170176] | [1.8919e-07, 0.0288551, 0.00313625] |
| rnc07_ejemplo_iii_fundacion | 9 | disp_norm | 0.0917081 | 0.143885 |
| rnc07_ejemplo_iii_fundacion | 9 | force_max | 341348 | 452426 |
| rnc07_ejemplo_iii_fundacion | 9 | force_norm | 2.70774e+06 | 3.55939e+06 |
| rnc07_ejemplo_iii_fundacion | 9 | periods | [0.480111, 0.440311, 0.29129, 0.134697, 0.123169, 0.0871234, 0.0675026, 0.0641443, 0.045362, 0.0424551, 0.0417847, 0.0294812] | [0.583311, 0.542055, 0.3482, 0.156848, 0.143563, 0.100481, 0.0747404, 0.0703208, 0.0498119, 0.0441703, 0.0432601, 0.0305385] |
| rnc07_ejemplo_iii_fundacion | 9 | reaction_max | [925.507, 449807, 341348, 2.03124e-09, 1.8242e-10, 0.00331067] | [6946.57, 447536, 452426, 5.64847e-09, 3.2977e-10, 14.7949] |
| rnc07_ejemplo_iii_fundacion | 9 | reaction_norm | 1.23736e+06 | 1.3938e+06 |
| rnc07_ejemplo_iii_fundacion | 10 | disp_max | [3.54761e-08, 3.18631e-08, 0.00489834, 0.000229121, 0.000286782, 3.49739e-14] | [2.57713e-05, 1.46981e-05, 0.00678441, 0.000232623, 0.000285768, 3.93971e-07] |
| rnc07_ejemplo_iii_fundacion | 10 | disp_norm | 0.0187147 | 0.0310617 |
| rnc07_ejemplo_iii_fundacion | 10 | force_max | 950367 | 954053 |
| rnc07_ejemplo_iii_fundacion | 10 | force_norm | 3.61969e+06 | 4.32915e+06 |
| rnc07_ejemplo_iii_fundacion | 11 | disp_max | [5.45021e-09, 4.83009e-09, 0.000709098, 2.39737e-05, 3.56753e-05, 7.09268e-15] | [5.64231e-06, 3.11615e-06, 0.000988937, 2.55607e-05, 3.64652e-05, 7.77032e-08] |
| rnc07_ejemplo_iii_fundacion | 11 | disp_norm | 0.00274437 | 0.00456691 |
| rnc07_ejemplo_iii_fundacion | 11 | force_max | 148933 | 149224 |
| rnc07_ejemplo_iii_fundacion | 11 | force_norm | 532855 | 637950 |
| rnc07_ejemplo_iii_fundacion | 12 | disp_max | [7.46101e-10, 9.93419e-10, 0.000283703, 4.33219e-05, 7.06949e-05, 2.31403e-16] | [7.82446e-08, 1.35863e-07, 0.000377301, 4.35186e-05, 7.07049e-05, 4.93706e-10] |
| rnc07_ejemplo_iii_fundacion | 12 | disp_norm | 0.000979805 | 0.00157937 |
| rnc07_ejemplo_iii_fundacion | 12 | force_max | 60161.4 | 60154.9 |
| rnc07_ejemplo_iii_fundacion | 12 | force_norm | 273421 | 296236 |
| rnc07_ejemplo_iii_fundacion | 13 | disp_max | [0.000526677, 1.37731e-10, 5.55212e-05, 5.92569e-06, 6.01005e-05, 9.79944e-17] | [0.000766325, 4.40317e-08, 0.000102137, 5.9526e-06, 0.000102869, 7.5715e-10] |
| rnc07_ejemplo_iii_fundacion | 13 | disp_norm | 0.0025432 | 0.00394548 |
| rnc07_ejemplo_iii_fundacion | 13 | force_max | 9611.91 | 12462.2 |
| rnc07_ejemplo_iii_fundacion | 13 | force_norm | 71053 | 88714.5 |
| rnc07_ejemplo_iii_fundacion | 14 | disp_max | [0.000526677, 1.37731e-10, 5.55212e-05, 5.92569e-06, 6.01005e-05, 9.79944e-17] | [0.000766325, 4.40317e-08, 0.000102137, 5.9526e-06, 0.000102869, 7.5715e-10] |
| rnc07_ejemplo_iii_fundacion | 14 | disp_norm | 0.0025432 | 0.00394548 |
| rnc07_ejemplo_iii_fundacion | 14 | force_max | 9611.91 | 12462.2 |
| rnc07_ejemplo_iii_fundacion | 14 | force_norm | 71053 | 88714.5 |
| rnc07_ejemplo_iii_fundacion | 15 | disp_max | [1.06085e-10, 0.000531878, 7.04202e-05, 5.87936e-05, 9.66985e-06, 8.99991e-17] | [1.07025e-08, 0.000794935, 0.000122469, 0.000112107, 9.67121e-06, 4.65696e-09] |
| rnc07_ejemplo_iii_fundacion | 15 | disp_norm | 0.00257782 | 0.00410616 |
| rnc07_ejemplo_iii_fundacion | 15 | force_max | 13099.1 | 15649.2 |
| rnc07_ejemplo_iii_fundacion | 15 | force_norm | 84411.1 | 107750 |
| rnc07_ejemplo_iii_fundacion | 16 | disp_max | [1.06085e-10, 0.000531878, 7.04202e-05, 5.87936e-05, 9.66985e-06, 8.99991e-17] | [1.07025e-08, 0.000794935, 0.000122469, 0.000112107, 9.67121e-06, 4.65696e-09] |
| rnc07_ejemplo_iii_fundacion | 16 | disp_norm | 0.00257782 | 0.00410616 |
| rnc07_ejemplo_iii_fundacion | 16 | force_max | 13099.1 | 15649.2 |
| rnc07_ejemplo_iii_fundacion | 16 | force_norm | 84411.1 | 107750 |

## 2026-12-15: ASCE 7 case spectra go on past TL along SD1 TL / T² (to 4 TL); Sa at the 10 s oscillator drops from Sa(TL) to SD1 TL / T²

| Example | Case | Quantity | Before | After |
|---|---|---|---|---|
| seaoc_v1_e2_spectrum | 2 | disp_max | [41.5639, 0, 0] | [26.6105, 0, 0] |
| seaoc_v1_e2_spectrum | 2 | disp_norm | 51.9896 | 41.0302 |
| seaoc_v1_e2_spectrum | 2 | force_norm | 9021.72 | 9017.46 |
| seaoc_v1_e2_spectrum | 2 | reaction_norm | 9021.09 | 9016.84 |
## 2026-12-22: tapered (nonprismatic) sections follow the variation law of the file

No example has a tapered member, so no pinned value moved. Members already split
into pieces keep their sections until the taper is edited or assigned again. A
6 m concrete cantilever (E = 30 GPa, 25 kN/m3) tapering from 0.3 x 0.6 m to
0.3 x 0.3 m, with 12 pieces:

| Variation | Quantity | Before | After |
|---|---|---|---|
| Linear | weight [kN] | 20.25 | 20.25 |
| Linear | tip deflection under 100 kN [mm] | 72.9031 | 61.0295 |
| Parabolic | weight [kN] | 22.5078 | 20.25 |
| Parabolic | tip deflection under 100 kN [mm] | 54.2027 | 69.1947 |
| Cubic | weight [kN] | 23.6367 | 20.25 |
| Cubic | tip deflection under 100 kN [mm] | 49.046 | 72.9031 |

A linear depth taper of a rectangle, which "Linear" used to take from the drawn
shape, is now "Cubic".
