# ADR 1: Python 3.12 with uv, strict types, small modules

Status: accepted.

Context: the pipeline is a learning and portfolio project that one person must be able to explain end to end, and it must run on a laptop with no account.

Options:

- Python 3.12 with uv for the environment, mypy in strict mode on `src/`, plain dicts and small dataclasses between modules.
- A typed data model library such as pydantic for every record: field checks are built in, but the model code and its own rules are one more thing to explain next to the JSON schema.
- Untyped scripts: the smallest setup, but nothing checks the shape of a value between modules.

Decision: the first option. The schema file is the one definition of a record, and jsonschema checks records against it.

Consequence: a type error or a record shape error is planned to stop `make all`. Only Python 3.12 is tested.
