import sys

from app.llm.providers import Classification, Provider


def check():
    g, m = Provider("groq"), Provider("gemini")
    print("AI mode", g.mode)
    if "--list" in sys.argv:
        if g.mode != "live":
            raise ValueError("Set live mode for discovery")
        print([x.id for x in g.client.models.list().data])
        print([x.name for x in m.client.models.list()])
        return
    result = g.generate_structured(
        ["Where is order NC-1001?"], Classification, "Classify support intent"
    )
    if (
        "ORDER_STATUS" not in result.intents
        or not m.generate_text(["Reply OK"], "test").text
    ):
        raise ValueError("Check model capabilities")
    for fn in [m.embed_documents, m.embed_queries]:
        print("Vector length", len(fn(["Synthetic package"])[0]))
    print("Provider checks passed", g.mode)


if __name__ == "__main__":
    try:
        check()
    except Exception as e:
        sys.exit(
            type(e).__name__
            + ": verify credentials, model IDs, task support and EMBEDDING_DIM."
        )
