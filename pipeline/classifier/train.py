import os
import csv
import random
import torch
import numpy as np

# HuggingFace Transformers
from transformers import (
    DistilBertTokenizer,
    DistilBertForSequenceClassification,
    Trainer,
    TrainingArguments
)

# For evaluation metrics
from sklearn.metrics import classification_report, accuracy_score

# Ensure determinism across runs
random.seed(42)
torch.manual_seed(42)
np.random.seed(42)

def main():
    """
    One-time training script to fine-tune DistilBERT for the Hermes Complexity Classifier.
    Predicts if a query is SIMPLE, MEDIUM, or COMPLEX.
    """
    
    # 1. Define paths relative to this script
    # This ensures the script can be run from anywhere and still find the data.
    current_dir = os.path.dirname(os.path.abspath(__file__))
    root_dir = os.path.dirname(os.path.dirname(current_dir))
    
    csv_path = os.path.join(root_dir, "data", "queries", "finance_queries.csv")
    model_save_dir = os.path.join(current_dir, "model")

    # 2. Define label mapping (as required by the classifier pipeline)
    label_map = {"SIMPLE": 0, "MEDIUM": 1, "COMPLEX": 2}
    reverse_label_map = {0: "SIMPLE", 1: "MEDIUM", 2: "COMPLEX"}

    # 3. Load the dataset from CSV
    queries = []
    labels = []
    
    print(f"Loading data from {csv_path}...")
    with open(csv_path, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for row in reader:
            label_str = row.get('label')
            query_str = row.get('query')
            if label_str in label_map and query_str:
                queries.append(query_str)
                labels.append(label_map[label_str])

    # 4. Train/Test Split (80% / 20%)
    # Combine queries and labels to shuffle them in unison
    dataset = list(zip(queries, labels))
    random.shuffle(dataset)
    
    split_idx = int(0.8 * len(dataset))
    train_data = dataset[:split_idx]
    test_data = dataset[split_idx:]
    
    train_queries, train_labels = zip(*train_data)
    test_queries, test_labels = zip(*test_data)
    
    print(f"Dataset split: {len(train_queries)} train, {len(test_queries)} test")

    # 5. Initialize the Tokenizer
    # We use distilbert-base-uncased since we are fine-tuning the matching DistilBERT model.
    print("Loading distilbert-base-uncased tokenizer...")
    tokenizer = DistilBertTokenizer.from_pretrained("distilbert-base-uncased")

    # Encode texts: truncation ensures texts fit in model bounds, padding enforces even batch sizes.
    train_encodings = tokenizer(list(train_queries), truncation=True, padding=True, max_length=64)
    test_encodings = tokenizer(list(test_queries), truncation=True, padding=True, max_length=64)

    # 6. Create custom PyTorch Dataset adapter
    # The Trainer API expects standard PyTorch Datasets.
    class HermesQueryDataset(torch.utils.data.Dataset):
        def __init__(self, encodings, labels):
            self.encodings = encodings
            self.labels = labels

        def __getitem__(self, idx):
            item = {key: torch.tensor(val[idx]) for key, val in self.encodings.items()}
            item['labels'] = torch.tensor(self.labels[idx], dtype=torch.long)
            return item

        def __len__(self):
            return len(self.labels)

    train_dataset = HermesQueryDataset(train_encodings, train_labels)
    test_dataset = HermesQueryDataset(test_encodings, test_labels)

    # 7. Initialize Sequence Classification Model
    print("Loading DistilBERT model for sequence classification...")
    # num_labels=3 matches our SIMPLE(0), MEDIUM(1), COMPLEX(2) schema.
    model = DistilBertForSequenceClassification.from_pretrained(
        "distilbert-base-uncased", 
        num_labels=3
    )

    # 8. Setup Training Arguments
    # These match the hyperparameters requested for the Hermes classifier tuning.
    training_args = TrainingArguments(
        output_dir=os.path.join(current_dir, "results"), # Where to store intermediary checkpoints
        num_train_epochs=3,                              # 3 epochs as required
        per_device_train_batch_size=16,                  # Batch size of 16 as required
        per_device_eval_batch_size=16,
        learning_rate=2e-5,                              # Learning rate 2e-5 as required
        weight_decay=0.01,
        evaluation_strategy="epoch",                     # Evaluate metrics at the end of each epoch
        save_strategy="epoch",
        load_best_model_at_end=True,                     # Retain the version with lowest eval loss
        logging_dir=os.path.join(current_dir, "logs"),
        logging_steps=10
    )

    # Define a helper to calculate standard classification accuracy during evaluation steps
    def compute_metrics(eval_pred):
        logits, true_eval_labels = eval_pred
        preds = np.argmax(logits, axis=-1)
        return {"accuracy": accuracy_score(true_eval_labels, preds)}

    # 9. Initialize the standard HuggingFace Trainer
    trainer = Trainer(
        model=model,
        args=training_args,
        train_dataset=train_dataset,
        eval_dataset=test_dataset,
        compute_metrics=compute_metrics
    )

    # 10. Start the fine-tuning process
    print("\nStarting training...")
    trainer.train()

    # 11. Final Evaluation & Prediction on the Test Set
    print("\nRunning final evaluation on the held-out test set...")
    predictions_output = trainer.predict(test_dataset)
    preds_labels = np.argmax(predictions_output.predictions, axis=-1)
    true_labels = predictions_output.label_ids

    # 12. Output full classification report to the console
    print("\n" + "="*50)
    final_acc = accuracy_score(true_labels, preds_labels) * 100
    print("Test Set Final Accuracy: {:.2f}%".format(final_acc))
    print("="*50)
    
    target_names = [reverse_label_map[i] for i in range(3)]
    print("\nClassification Report (Precision / Recall / F1):")
    print(classification_report(true_labels, preds_labels, target_names=target_names))

    # 13. Save the model and tokenizer to be loaded by pipeline/classifier/classifier.py
    os.makedirs(model_save_dir, exist_ok=True)
    print(f"\nSaving finalized model and tokenizer to: {model_save_dir}")
    trainer.save_model(model_save_dir)
    tokenizer.save_pretrained(model_save_dir)
    print("Model saved successfully. Training script complete.")

if __name__ == "__main__":
    main()
