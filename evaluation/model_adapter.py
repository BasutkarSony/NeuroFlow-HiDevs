import asyncio
import json
import re
from typing import Any

from providers.base import ChatMessage


class EvaluationModelAdapter:
    """Expose the structured operations required by the evaluation metrics."""

    def __init__(self, provider):
        self.provider = provider

    async def _complete_json(self, instruction: str, payload: dict[str, Any]) -> Any:
        response = await self.provider.complete(
            [
                ChatMessage(
                    role="system",
                    content=(
                        "You are an evaluation component. Follow the requested "
                        "output schema exactly. Return valid JSON only."
                    ),
                ),
                ChatMessage(
                    role="user",
                    content=(
                        f"{instruction}\n\n"
                        f"Input JSON:\n{json.dumps(payload, ensure_ascii=False)}"
                    ),
                ),
            ],
            temperature=0,
        )
        raw = response.content.strip()
        raw = re.sub(r"^\`\`\`(?:json)?\s*|\s*\`\`\`$", "", raw, flags=re.I)
        try:
            return json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ValueError("Evaluation model returned invalid JSON") from exc

    async def extract_claims(self, answer: str) -> list[str]:
        result = await self._complete_json(
            "Extract the distinct factual claims made in the answer. "
            'Return {"claims": ["claim"]}.',
            {"answer": answer},
        )
        claims = result.get("claims", []) if isinstance(result, dict) else result
        if not isinstance(claims, list):
            raise ValueError("Evaluation model returned an invalid claims list")
        return [item.strip() for item in claims if isinstance(item, str) and item.strip()]

    async def check_claim(self, claim: str, context: str) -> str:
        result = await self._complete_json(
            "Judge whether the context supports the claim. "
            'Return {"verdict":"yes"}, {"verdict":"partial"}, or {"verdict":"no"}.',
            {"claim": claim, "context": context},
        )
        verdict = result.get("verdict") if isinstance(result, dict) else result
        return self._normalize_verdict(verdict)

    async def check_claims(self, claims: list[str], context: str) -> list[str]:
        return await asyncio.gather(
            *[
                self.check_claim(claim, context)
                for claim in claims
            ]
        )

    async def generate_questions(self, answer: str, count: int = 4) -> list[str]:
        result = await self._complete_json(
            "Generate concise questions that the answer directly addresses. "
            f'Return {{"questions": ["question"]}} with at most {count} questions.',
            {"answer": answer, "count": count},
        )
        questions = result.get("questions", []) if isinstance(result, dict) else result
        if not isinstance(questions, list):
            raise ValueError("Evaluation model returned an invalid questions list")
        return [item.strip() for item in questions if isinstance(item, str) and item.strip()][:count]

    async def embed(self, texts: list[str]) -> list[list[float]]:
        return await self.provider.embed(texts)

    async def check_chunk_usefulness(
        self,
        query: str,
        chunks: list[str],
        answer: str,
    ) -> list[str]:
        return await asyncio.gather(
            *[
                self._check_chunk(query, chunk, answer)
                for chunk in chunks
            ]
        )

    async def _check_chunk(self, query: str, chunk: str, answer: str) -> str:
        result = await self._complete_json(
            "Decide whether the chunk provides useful evidence for answering "
            "the query and is relevant to the supplied answer. "
            'Return {"verdict":"yes"} or {"verdict":"no"}.',
            {"query": query, "chunk": chunk, "answer": answer},
        )
        verdict = result.get("verdict") if isinstance(result, dict) else result
        return "yes" if self._normalize_verdict(verdict) == "yes" else "no"

    async def check_sentence_attribution(
        self,
        sentences: list[str],
        context: str,
    ) -> list[str]:
        return await asyncio.gather(
            *[
                self._check_sentence(sentence, context)
                for sentence in sentences
            ]
        )

    async def _check_sentence(self, sentence: str, context: str) -> str:
        result = await self._complete_json(
            "Decide whether the sentence is supported by the context. "
            'Return {"verdict":"yes"} or {"verdict":"no"}.',
            {"sentence": sentence, "context": context},
        )
        verdict = result.get("verdict") if isinstance(result, dict) else result
        return "yes" if self._normalize_verdict(verdict) == "yes" else "no"

    @staticmethod
    def _normalize_verdict(value: Any) -> str:
        verdict = str(value).strip().lower()
        if verdict not in {"yes", "partial", "no"}:
            raise ValueError("Evaluation model returned an invalid verdict")
        return verdict
