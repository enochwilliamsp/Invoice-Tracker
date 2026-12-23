# Uploads the training file to Adaption without changing any row.
# To run it yourself in Google Colab (colab.research.google.com):
#   1. In a cell, run:  !pip install adaption
#   2. Click the folder icon on the left and upload training_adaption.csv.
#   3. In another cell, run:
#        import os, getpass
#        os.environ["ADAPTION_API_KEY"] = getpass.getpass("Adaption key: ")
#      Paste your key in the box that appears. It stays hidden.
#   4. Paste this whole file into a new cell and run it.
# This uploads only. It does not start training.

import csv
from adaption import Adaption

FILE = "training_adaption.csv"

# Look at the file first. Adaption needs at least 1,000 rows to train.
with open(FILE, encoding="utf-8", newline="") as f:
    rows = list(csv.DictReader(f))
print("Rows in the file:", len(rows))
print("Labels:", sorted({row["completion"] for row in rows}))

# Sign in. Adaption() reads the key you stored in ADAPTION_API_KEY.
client = Adaption()

# Upload. "raw" means: keep my rows exactly as they are.
# column_mapping says which column is the question and which is the answer.
dataset = client.datasets.upload_file(
    FILE,
    name="invoice-blockers",
    processing_mode="raw",
    column_mapping={"prompt": "prompt", "completion": "completion"},
)
print("Dataset ID:", dataset.dataset_id)

# Wait until Adaption has read the file, then check the row count matches.
result = client.datasets.wait_for_completion(dataset.dataset_id)
print("Status:", result.status)
print("Rows Adaption received:", result.row_count)
