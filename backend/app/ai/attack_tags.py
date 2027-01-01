"""What each attack tag asks about, in the words the model is given.

The names and which persona uses them are workflow policy
(ATTACK_TAGS_BY_PERSONA in app/services/simulation_workflow_service.py). A bare
name such as "Moat" was not enough: in the live checks some questions carried
the right tag but asked about something else.
"""

ATTACK_TAG_MEANINGS: dict[str, str] = {
    # skeptical_vc
    "Market Size": "how many customers could buy this, and how much they would spend in total",
    "Moat": "what the startup will have that a well-funded rival could not copy quickly",
    "Retention": "whether customers keep coming back after they first use it",
    "Revenue Logic": "who pays, how much, what it costs to serve them, and whether that adds up",
    "First 100 Users": "exactly who the first customers are and how the founder will reach them",
    "Why Now": "what changed recently that makes this possible or needed today, and not years ago",
    "Competition": "what customers use today instead, and why they would switch",
    "Defensibility": "what protects the business once it works, such as data, contracts or habit",
    # technical_judge
    "AI Justification": "why this needs AI at all, compared with plain rules or ordinary software",
    "Architecture": "which parts the system has and how they work together",
    "Scalability": "what breaks first when usage grows a lot",
    "Latency": "how long a user waits for a result, and what takes the time",
    "Data Quality": "where the data comes from and how errors or gaps in it are handled",
    "Failure Mode": "what happens when the system is wrong or down, and who notices",
    "Simpler Alternative": "the simplest thing that could do the same job, and why it is not enough",
    "Technical Feasibility": "whether this team can really build the hardest part",
    # hackathon_judge
    "Novelty": "what is new here compared with what already exists",
    "Demo Clarity": "what the audience would see working, step by step",
    "MVP Strength": "what already works today and what is only planned",
    "User Pain": "who has this problem, how often, and how much it hurts",
    "AI Load-Bearing": "what would be left of the product if the AI part were removed",
    "Backyard Fit": "why this team knows this problem and these users first-hand",
    "Practical Impact": "what gets measurably better for a real user",
    "Judging Memorability": "the one thing a judge should still remember tomorrow",
    "General Pressure": "the weakest part of the pitch so far",
}


def describe_tag(tag: str) -> str:
    """"Moat (what the startup ...)", or just the name of an unknown tag."""
    meaning = ATTACK_TAG_MEANINGS.get(tag)
    return f"{tag} ({meaning})" if meaning else tag
