from transformers import pipeline
import time

print("Loading model into RTX 3070 VRAM...")
# device=0 targets your primary GPU
classifier = pipeline(
    "zero-shot-classification",
    model="MoritzLaurer/mDeBERTa-v3-base-mnli-xnli",
    device=0
)

# Your predefined categories
categories = ["Dining", "Groceries", "Transport", "Utilities", "Entertainment", "Other"]

# Raw bank strings
transactions = [
    "CB 06/10 BISTROT DES AMIS -55.00 EUR",
    "PRLV SEPA UBER EATS",
    "CB 1410 CARREFOUR PARIS",
    "SNCF INTERCITES PARIS ALGER" # Adding a travel example
]

print("\nStarting classification...\n")

for tx in transactions:
    start_time = time.time()

    # The model calculates probabilities in a single pass
    result = classifier(tx, categories)

    end_time = time.time()

    best_category = result["labels"][0]
    confidence = result["scores"][0] * 100

    print(f"Transaction : {tx}")
    print(f"Category    : {best_category} ({confidence:.1f}% confidence)")
    print(f"Time taken  : {(end_time - start_time) * 1000:.2f} ms\n")
