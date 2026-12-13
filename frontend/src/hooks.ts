"use client";

import { useEffect, useState } from "react";

type Source = {
  [key: string]: unknown;
};

type Citation = {
  [key: string]: unknown;
};

type StreamState = {
  runId: string | null;
  tokens: string;
  sources: Source[];
  citations: Citation[];
  done: boolean;
  error: string | null;
};

function createInitialStreamState(runId: string | null): StreamState {
  return {
    runId,
    tokens: "",
    sources: [],
    citations: [],
    done: false,
    error: null,
  };
}

export function useSSEStream(runId: string | null) {
  const [streamState, setStreamState] = useState<StreamState>(
    () => createInitialStreamState(runId)
  );

  useEffect(() => {
    if (!runId) return;

    const controller = new AbortController();

    const updateStreamState = (
      update: (current: StreamState) => StreamState
    ) => {
      if (controller.signal.aborted) return;

      setStreamState((current) => {
        const base =
          current.runId === runId
            ? current
            : createInitialStreamState(runId);

        return update(base);
      });
    };

    const stream = async () => {
      try {
        const response = await fetch(`/backend/query/${runId}/stream`, {
          signal: controller.signal,
          headers: {
            Accept: "text/event-stream",
          },
        });

        if (!response.ok || !response.body) {
          throw new Error(`SSE request failed (${response.status})`);
        }

        const reader = response.body.getReader();
        const decoder = new TextDecoder();
        let buffer = "";

        while (true) {
          const { value, done: readerDone } = await reader.read();

          if (readerDone) break;

          buffer += decoder.decode(value, { stream: true });

          const events = buffer.split("\n\n");
          buffer = events.pop() ?? "";

          for (const rawEvent of events) {
            const dataLine = rawEvent
              .split("\n")
              .find((line) => line.startsWith("data:"));

            if (!dataLine) continue;

            const data = JSON.parse(dataLine.slice(5).trim());

            if (data.type === "retrieval_complete") {
              updateStreamState((current) => ({
                ...current,
                sources: data.sources ?? [],
              }));
            }

            if (data.type === "token") {
              updateStreamState((current) => ({
                ...current,
                tokens: current.tokens + (data.delta ?? ""),
              }));
            }

            if (data.type === "done") {
              updateStreamState((current) => ({
                ...current,
                citations: data.citations ?? [],
                done: true,
              }));
              return;
            }

            if (data.type === "error") {
              updateStreamState((current) => ({
                ...current,
                error: data.message ?? "Generation failed.",
              }));
              return;
            }
          }
        }
      } catch (err) {
        if (!controller.signal.aborted) {
          updateStreamState((current) => ({
            ...current,
            error:
              err instanceof Error
                ? err.message
                : "SSE connection failed.",
          }));
        }
      }
    };

    void stream();

    return () => controller.abort();
  }, [runId]);

  const visibleState =
    streamState.runId === runId
      ? streamState
      : createInitialStreamState(runId);

  return {
    tokens: visibleState.tokens,
    sources: visibleState.sources,
    citations: visibleState.citations,
    done: visibleState.done,
    error: visibleState.error,
  };
}
