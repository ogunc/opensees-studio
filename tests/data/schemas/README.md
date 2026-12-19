# Older project files

One file per layout the loader still accepts, for
`tests/unit/test_save_load_audit.py::test_an_older_file_migrates_once`.

| File | Layout | Taken from |
|---|---|---|
| `schema_none_2d.osmodel` | no `schema_version`, 2D in the X-Y plane | `examples/basic_truss.osmodel` at 8d516098, with the version key taken out |
| `schema_1_2d.osmodel` | schema 1, 2D in the X-Y plane, generated Path series inline | `examples/ex4_portal2d_elastic_element.osmodel` at 8d516098 |
| `schema_1_3d.osmodel` | schema 1, 3D | `examples/portal_frame.osmodel` at 8d516098 |
| `schema_1_record.osmodel` | schema 1, a record embedded in a Path series that names its file (`motion.txt`) | written for the test |
| `schema_2_2d_record.osmodel` | schema 2, 2D in the X-Y plane, a catalogued record (`data/BM68elc.acc`, copied from `examples/data` by the test) | `examples/ex1a_canti2d.osmodel` at dd67bf70 |
| `schema_2_3d.osmodel` | schema 2, 3D | `examples/space_frame_3d.osmodel` at dd67bf70 |

Do not regenerate these: they are what older builds wrote.
