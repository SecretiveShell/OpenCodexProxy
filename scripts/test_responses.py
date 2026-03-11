#!/usr/bin/env python3

from openai import OpenAI


def main() -> None:
    client = OpenAI(
        base_url="http://localhost:1455/v1",
        api_key="abc",
    )
    stream = client.responses.create(
        model="gpt-5.2-codex",
        instructions="You are a concise assistant.",
        store=False,
        stream=True,
        input=[
            {
                "role": "user",
                "content": [{"type": "input_text", "text": "Reply with exactly: ok"}],
            }
        ],
    )
    for event in stream:
        if event.type == "response.output_text.delta":
            print(event.delta, end="", flush=True)
    print()


if __name__ == "__main__":
    main()
