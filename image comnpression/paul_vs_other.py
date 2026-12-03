"""
Paul vs. the rest of the New Testament
--------------------------------------
A random forest learns to tell chapters of Paul's letters apart from the rest
of the Greek New Testament. Then we look at which words it relied on.

Setup (once), in the folder where this script lives:
    git clone https://github.com/morphgnt/sblgnt.git
    pip install pandas scikit-learn

No git? Download the ZIP from https://github.com/morphgnt/sblgnt, unzip it,
and rename the folder to "sblgnt" so it sits next to this script.
"""

from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics import classification_report
from sklearn.model_selection import train_test_split

DATA_FOLDER = Path("sblgnt")

# The 13 letters traditionally attributed to Paul (abbreviations from the file names).
# Experiment: drop the disputed ones (Eph, Col, 2Th, 1Ti, 2Ti, Tit) and see what changes.
PAUL = ["Ro", "1Co", "2Co", "Ga", "Eph", "Php", "Col", "1Th", "2Th", "1Ti", "2Ti", "Tit", "Phm"]

# True  -> dictionary forms ("lemmas"): λόγος, λόγου, λόγῳ all count as λόγος
# False -> words exactly as they appear in the text
USE_LEMMAS = True


# 1. Read the Greek New Testament ---------------------------------------------
# MorphGNT has one word per line, already split up with punctuation removed:
#   060101 N- ----NSM- Παῦλος Παῦλος Παῦλος Παῦλος
#   (book/chapter/verse, part of speech, parsing, text, word, normalized word, lemma)
# So "tokenizing" here just means picking which form of each word to keep.
rows = []
for path in sorted(DATA_FOLDER.glob("*-morphgnt.txt")):
    book = path.name.split("-")[1]  # "66-Ro-morphgnt.txt" -> "Ro"
    for line in path.read_text(encoding="utf-8").splitlines():
        bcv, pos, parsing, text, word, normalized, lemma = line.split()
        rows.append({
            "book": book,
            "chapter": int(bcv[2:4]),  # "060101" -> chapter 01
            "token": lemma if USE_LEMMAS else normalized,
        })

words = pd.DataFrame(rows)
print(f"Read {len(words):,} words from {words['book'].nunique()} books\n")


# 2. Glue the words back together: one document per chapter ------------------
chapters = (
    words.groupby(["book", "chapter"], sort=False)["token"]
    .agg(" ".join)
    .reset_index(name="text")
)
chapters["label"] = np.where(chapters["book"].isin(PAUL), "Paul", "Other")
print(chapters["label"].value_counts(), "\n")


# 3. Hold back 25% of the chapters to test the model on -----------------------
train, test = train_test_split(
    chapters, test_size=0.25, stratify=chapters["label"], random_state=42
)


# 4. Turn each chapter into a TF-IDF vector -----------------------------------
# token_pattern=r"\S+"  splits on spaces, which keeps one-letter words like ὁ ("the")
# lowercase=False       MorphGNT already lowercases everything except names
# min_df=3              ignore words that appear in fewer than 3 chapters
vectorizer = TfidfVectorizer(token_pattern=r"\S+", lowercase=False, min_df=3)
X_train = vectorizer.fit_transform(train["text"])
X_test = vectorizer.transform(test["text"])
print(f"Vocabulary: {X_train.shape[1]:,} words\n")


# 5. Train a random forest and check it on the held-back chapters -------------
model = RandomForestClassifier(n_estimators=500, random_state=42)
model.fit(X_train, train["label"])
print(classification_report(test["label"], model.predict(X_test)))


# 6. Which words did the model rely on? ----------------------------------------
# feature_importances_ tells us HOW MUCH the forest used each word, but not in
# which direction. So we also compare each word's average TF-IDF score in
# Paul's chapters vs. everyone else's.
X_all = vectorizer.transform(chapters["text"])
tfidf = pd.DataFrame(X_all.toarray(), columns=vectorizer.get_feature_names_out())
is_paul = chapters["label"] == "Paul"

results = pd.DataFrame({
    "importance": model.feature_importances_,
    "avg_in_paul": tfidf[is_paul].mean(),
    "avg_in_other": tfidf[~is_paul].mean(),
})
results["more_common_in"] = np.where(
    results["avg_in_paul"] > results["avg_in_other"], "Paul", "Other"
)

top = results.sort_values("importance", ascending=False).head(30).round(4)
print("Most important words that are MORE common in Paul:")
print(top[top["more_common_in"] == "Paul"], "\n")
print("Most important words that are MORE common in the rest of the NT:")
print(top[top["more_common_in"] == "Other"])
