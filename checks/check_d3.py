"""Tool check 2: ask d3 (on Ollama) one choice question and print the probability of each option."""

import time

import ollama

start = time.monotonic()
resp = ollama.systemone(
    model="d3:2b",
    state="You are a passenger on platform 2. Your train leaves in one minute. "
          "You just realised your suitcase is still in the cafe, two minutes' walk away.",
    questions={
        "action": {
            "type": "choice",
            "instructions": "What does the passenger do?",
            "criteria": {
                "run_for_suitcase": "Go back to the cafe for the suitcase and miss the train.",
                "board_train": "Board the train and leave the suitcase behind.",
                "ask_staff": "Ask a member of staff to send the suitcase on later.",
            },
        }
    },
)
ans = resp.answers["action"]
print(f"d3 chose: {ans.choice}  (confidence {ans.confidence:.2f}, {time.monotonic() - start:.2f}s, "
      f"{resp.usage.input_tokens} in / {resp.usage.output_tokens} out tokens)")
for option, p in sorted(ans.probabilities.items(), key=lambda kv: -kv[1]):
    print(f"  {p:6.1%}  {option}")
