"""Help choose POLICY_MAX_DISTANCE from your own data.

Shows the closest-chunk distance for questions the policies answer and for questions
they do not, and suggests a threshold between the two groups. Put the value in .env
and write the numbers in the report.
"""
from support import retrieve_policy

ANSWERABLE = [
    "How long does standard delivery take?",
    "Do you ship to the United States?",
    "How much does shipping cost?",
    "Can I change my address after ordering?",
    "What happens if my package never arrives?",
    "How many days do I have to return an item?",
    "Who pays for return shipping?",
    "When will I get my refund?",
    "Can I exchange my shoes for another size?",
    "How do I cancel an order?",
]
NOT_ANSWERABLE = [
    "Who won the football match yesterday?",
    "What is the capital of France?",
    "Recommend a good pasta recipe",
    "How do I reset my router?",
    "Do you offer a warranty extension on laptops?",
    "Can I pay in monthly installments?",
]


def best(question):
    return retrieve_policy(question, n_results=1)[0]["distance"]


if __name__ == "__main__":
    good = [(q, best(q)) for q in ANSWERABLE]
    bad = [(q, best(q)) for q in NOT_ANSWERABLE]

    print("Questions the policies answer (best distance):")
    for q, d in good:
        print(f"  {d:.3f}  {q}")
    print("\nQuestions the policies do NOT answer (best distance):")
    for q, d in bad:
        print(f"  {d:.3f}  {q}")

    worst_good, best_bad = max(d for _, d in good), min(d for _, d in bad)
    print(f"\nFarthest answerable: {worst_good:.3f} | closest unanswerable: {best_bad:.3f}")
    if worst_good < best_bad:
        print(f"Clean gap. Suggested POLICY_MAX_DISTANCE = {(worst_good + best_bad) / 2:.2f}")
    else:
        print("The groups overlap: pick a threshold that favors the groups you care about and rely on "
              "the LLM's NO_INFO rule for the borderline questions (see README).")
