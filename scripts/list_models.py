#!/usr/bin/env python3

from openai import OpenAI


def main() -> None:
    client = OpenAI(
        base_url="http://localhost:1455/v1",
        api_key="abc",
    )
    models = client.models.list()
    for model in models.data:
        print(model.id)


if __name__ == "__main__":
    main()
