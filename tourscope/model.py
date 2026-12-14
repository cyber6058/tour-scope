"""Local language model. No hosted inference and no loading arbitrary plugins."""

import json

from get_model import MODEL, checked


class Qwen:
    name = "Qwen2.5-1.5B-Instruct-Q4_K_M"

    def __init__(self):
        if not checked(MODEL):
            raise RuntimeError("Run python get_model.py first.")
        from llama_cpp import Llama, LlamaGrammar

        self.lib = LlamaGrammar
        self.llm = Llama(
            model_path=str(MODEL),
            n_ctx=1536,
            n_threads=4,
            n_batch=384,
            verbose=False,
            seed=124,
            chat_format="chatml",
        )
        self.g = {}

    def reply(self, system, question, options):
        if tuple(options) not in self.g:
            choices = " | ".join(json.dumps(s) for s in options)
            self.g[tuple(options)] = self.lib.from_string(
                "root ::= " + choices, verbose=False
            )
        answer = self.llm.create_chat_completion(
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": question},
            ],
            temperature=0,
            max_tokens=9,
            repeat_penalty=1.0,
            grammar=self.g[tuple(options)],
        )
        choice = answer["choices"][0]
        val = choice["message"]["content"].strip()
        if val not in options:
            raise RuntimeError("Model gave an invalid tool choice.")
        return {
            "choice": val,
            "input": answer["usage"]["prompt_tokens"],
            "output": answer["usage"]["completion_tokens"],
            "finish": choice["finish_reason"],
        }
