# AI & Machine Learning: An Engineering Guide

> A practical reference to AI, machine learning, deep learning, generative AI, mathematical foundations, model development, evaluation, deployment, and applications in ECE and creative-production systems.

**Audience:** Engineering students and developers who want to understand both the concepts and the complete path from raw data to a deployed AI system.

## Contents

1. [The big picture](#1-the-big-picture)
2. [Core components and terminology](#2-core-components-and-terminology)
3. [Types of machine learning](#3-types-of-machine-learning)
4. [Common ML problem types](#4-common-ml-problem-types)
5. [The end-to-end ML lifecycle](#5-the-end-to-end-ml-lifecycle)
6. [Data preparation and feature engineering](#6-data-preparation-and-feature-engineering)
7. [Training, loss functions and optimisation](#7-training-loss-functions-and-optimisation)
8. [Major ML algorithms](#8-major-ml-algorithms)
9. [Neural networks and deep learning](#9-neural-networks-and-deep-learning)
10. [Generative AI and large language models](#10-generative-ai-and-large-language-models)
11. [Evaluation and generalisation](#11-evaluation-and-generalisation)
12. [Deployment, inference and MLOps](#12-deployment-inference-and-mlops)
13. [Mathematical reference](#13-mathematical-reference)
14. [Tools and practical learning stack](#14-tools-and-practical-learning-stack)
15. [ECE example: motor condition monitoring](#15-ece-example-motor-condition-monitoring)
16. [How these concepts map to Kestrel](#16-how-these-concepts-map-to-kestrel)
17. [Quick glossary](#17-quick-glossary)
18. [Learning path and references](#18-learning-path-and-references)

---

## 1. The big picture

### 1.1 Artificial Intelligence (AI)

**Artificial Intelligence** is the broad field of building systems that perform tasks associated with capabilities such as perception, reasoning, language understanding, planning, decision-making and content generation.

AI includes rule-based systems, search, logic, optimisation, machine learning and combinations of these approaches.

### 1.2 Machine Learning (ML)

**Machine Learning** is a branch of AI in which a system learns useful patterns or relationships from data. Rather than manually writing every decision rule, developers choose a learning method, provide data and define an objective.

Example: Instead of manually writing every rule for identifying a faulty motor, train a model using labelled measurements from normal and faulty operating conditions.

### 1.3 Deep Learning (DL)

**Deep Learning** is a subfield of ML based on neural networks with multiple processing layers. Deep networks can learn complex representations from data and are widely used for images, audio, language, video and sensor signals.

### 1.4 Generative AI

**Generative AI** describes systems that produce new content, such as text, images, audio, video or code. Most modern generative systems use deep-learning architectures, including Transformers, diffusion models and autoregressive neural networks.

Generative AI is best understood as a capability or family of applications, not as one specific algorithm.

### 1.5 Data science

**Data science** combines statistics, programming, data engineering, visualisation and domain knowledge to extract useful information from data. It overlaps with ML but also includes analysis that does not require training a predictive model.

### 1.6 Relationship at a glance

- AI is the broadest field.
- ML is one major way to build AI systems.
- DL is a family of ML methods based on deep neural networks.
- Generative AI describes systems that generate content; most current examples use DL.
- Data science overlaps with AI/ML but has a broader analytical scope.

**Example — electronic-component inspection**

- Rule-based system: apply explicitly written inspection rules.
- ML: learn to classify components from labelled measurements or images.
- DL: learn visual features from component images using a CNN or vision Transformer.
- Generative AI: create synthetic training images or generate inspection reports, subject to quality checks.

---

## 2. Core components and terminology

A typical ML system contains:

| Component | Meaning |
|---|---|
| Data | Examples used to develop and evaluate the system |
| Sample / observation | One record or example |
| Feature | An input variable supplied to a model |
| Label / target | Desired answer in supervised learning |
| Algorithm | Procedure used to learn from data |
| Model | Fitted mathematical system that makes predictions |
| Parameter | Value learned during training, such as a weight or bias |
| Hyperparameter | Configuration chosen outside ordinary parameter learning |
| Loss function | Numerical objective measuring prediction error during training |
| Optimiser | Algorithm that updates learnable parameters |
| Metric | Measure used to assess model performance |
| Inference | Using a trained model to produce an output |
| Deployment | Integrating the model into a real application or system |

### Algorithm vs model vs parameters vs hyperparameters

These terms are related but not interchangeable.

- **Algorithm:** Linear regression is a learning method.
- **Model:** The fitted relationship after training.
- **Parameters:** Learned coefficients such as slope and intercept.
- **Hyperparameters:** Settings such as regularisation strength, tree depth, learning rate or batch size.

For example, in a linear model:

\[
\hat y = wx+b
\]

The learning procedure is the algorithm; the fitted equation is the model; \(w\) and \(b\) are parameters.

---

## 3. Types of machine learning

### 3.1 Supervised learning

The model learns from labelled examples: each input is paired with a known target.

Examples:
- Predict motor temperature from operating measurements.
- Classify an image as defective or non-defective.
- Predict energy consumption from weather and load data.

Typical tasks: regression and classification.

### 3.2 Unsupervised learning

The model receives data without target labels and attempts to discover structure.

Examples:
- Group motors by similar vibration patterns.
- Find clusters of similar users.
- Reduce hundreds of measured variables to a smaller representation.

Typical tasks: clustering, dimensionality reduction and some forms of anomaly detection.

### 3.3 Semi-supervised learning

Uses a relatively small labelled dataset together with a larger unlabelled dataset. It is useful when obtaining labels is expensive or requires expert review.

### 3.4 Self-supervised learning

Creates training targets from the data itself. A language model, for example, can learn by predicting the next token or reconstructing masked parts of an input.

Self-supervised pretraining is a major technique behind modern language and representation models.

### 3.5 Reinforcement learning (RL)

An **agent** interacts with an **environment**, takes actions and receives rewards or penalties. It learns a policy for selecting actions to maximise expected cumulative reward.

| Term | Meaning |
|---|---|
| Agent | Learner or decision-maker |
| Environment | System the agent interacts with |
| State | Representation of the current situation |
| Action | Choice made by the agent |
| Reward | Feedback signal |
| Policy | Strategy for choosing actions |
| Episode | Sequence of interaction from start to termination |

Examples include robot navigation, game-playing and resource allocation.

---

## 4. Common ML problem types

| Problem | Goal | Example |
|---|---|---|
| Regression | Predict a continuous number | Estimate motor temperature |
| Classification | Predict a category | Normal / faulty |
| Clustering | Group similar observations | Group operating profiles |
| Dimensionality reduction | Represent data with fewer variables | Compress sensor features |
| Anomaly detection | Identify unusual observations | Detect abnormal current |
| Forecasting | Predict future values | Forecast next-hour demand |
| Recommendation | Rank or suggest relevant items | Recommend content |

A quick memory aid:

- Regression: **How much?**
- Classification: **Which class?**
- Clustering: **Which group?**
- Forecasting: **What happens next?**
- Anomaly detection: **Is this unusual?**

---

## 5. The end-to-end ML lifecycle

A practical ML project is iterative. A common lifecycle is:

~~~mermaid
flowchart TD
    A[Define problem and success criteria] --> B[Collect data]
    B --> C[Explore and understand data]
    C --> D[Clean and preprocess]
    D --> E[Engineer and select features]
    E --> F[Split into train, validation and test]
    F --> G[Choose baseline and candidate models]
    G --> H[Train model]
    H --> I[Evaluate on validation data]
    I --> J{Performance acceptable?}
    J -- No --> K[Revisit data, features, model or hyperparameters]
    K --> H
    J -- Yes --> L[Final evaluation on test data]
    L --> M[Package and deploy]
    M --> N[Monitor performance and data]
    N --> O[Maintain, update or retrain]
~~~

### Stage 1 — Problem definition

State:
- What decision or prediction is needed?
- Who or what will use the output?
- What counts as success?
- What are the costs of false positives and false negatives?
- What latency, memory, privacy or hardware constraints apply?

A vague goal such as “use AI to improve maintenance” should become a measurable problem such as “identify likely bearing faults from vibration windows early enough to schedule inspection.”

### Stage 2 — Data collection

Potential sources:
- Sensors and data-acquisition systems.
- Images, video and audio.
- Databases and spreadsheets.
- Logs, documents and APIs.
- Simulators and synthetic-data generators.

Record units, sampling rates, timestamps, sensor calibration, collection conditions and label provenance. Poorly documented data can undermine an otherwise good model.

### Stage 3 — Exploratory data analysis (EDA)

EDA helps understand:
- Dataset size and structure.
- Data types and units.
- Missing values and duplicates.
- Distributions and class balance.
- Outliers and possible sensor faults.
- Relationships between variables.
- Changes over time or across data sources.

Common visualisations include histograms, box plots, scatter plots, correlation matrices and time-series plots.

### Stage 4 — Preprocessing and feature engineering

Clean and transform the data, then create useful model inputs. Details are covered in Section 6.

### Stage 5 — Dataset splitting

A common split is 70% training, 15% validation and 15% test, but there is no universally correct ratio.

- **Training set:** Used to fit model parameters.
- **Validation set:** Used for model selection, hyperparameter tuning and development decisions.
- **Test set:** Held back for final evaluation.

For time-series prediction, use chronological splits. For grouped data (for example, multiple readings from the same motor or patient), keep related records in the same split where necessary. Randomly splitting correlated records can cause leakage.

### Stage 6 — Baseline and model selection

Start with a simple baseline. A complicated neural network is not automatically better than logistic regression, a decision tree or a well-designed rule-based system.

Choose models based on the problem, dataset size, interpretability, compute budget and deployment constraints.

### Stage 7 — Training and tuning

Fit the model on training data. Use validation data to compare models and tune hyperparameters. Avoid repeatedly tuning against the test set.

### Stage 8 — Final evaluation

Evaluate the selected model on the held-out test data, using metrics that reflect the actual application.

### Stage 9 — Deployment and monitoring

Package the model, integrate preprocessing, expose an inference interface and monitor real-world behaviour. Retraining should be driven by evidence and a controlled validation process, not simply by a calendar.

---

## 6. Data preparation and feature engineering

Real-world data is rarely ready for direct model training.

### 6.1 Missing values

Possible approaches:
- Remove records when missingness is limited and removal is justified.
- Impute numerical values using training-set mean or median.
- Impute categorical values using a suitable category.
- Use a model that supports missing values.
- Add a missingness indicator when the fact that a value is missing carries information.

Do not calculate imputation values using the test set.

### 6.2 Outliers

Outliers may be:
- Measurement errors.
- Data-entry mistakes.
- Rare but valid operating conditions.
- The faults the system is supposed to detect.

Investigate before removing them. Blind outlier removal can erase the events an anomaly detector should identify.

### 6.3 Normalisation

Min-max scaling to the interval \([0,1]\):

\[
x' = \frac{x-x_{\min}}{x_{\max}-x_{\min}}
\]

This is useful when features have different numeric ranges. If the training minimum equals the maximum, handle that constant feature explicitly.

### 6.4 Standardisation

Z-score transformation:

\[
z = \frac{x-\mu}{\sigma}
\]

where \(\mu\) and \(\sigma\) are estimated from the training data. Standardised features have training-set mean approximately zero and standard deviation approximately one.

### 6.5 Categorical encoding

One-hot encoding converts categories into binary indicator columns.

| Component | Resistor | Capacitor | Inductor |
|---|---:|---:|---:|
| Resistor | 1 | 0 | 0 |
| Capacitor | 0 | 1 | 0 |
| Inductor | 0 | 0 | 1 |

Ordinal encoding is appropriate only when category order is meaningful. Arbitrarily assigning numbers to nominal categories can imply a false ordering.

### 6.6 Feature engineering

Feature engineering uses domain knowledge to construct informative inputs.

For sensor data, useful features may include:
- Mean, median and standard deviation.
- RMS and peak amplitude.
- Peak-to-peak range.
- Skewness and kurtosis.
- Frequency-domain peaks and band energy.
- Rate of change and rolling statistics.

For text, features may include token counts, embeddings and linguistic indicators. For images, features may be learned automatically by CNNs or vision Transformers.

### 6.7 Data leakage

**Data leakage** occurs when information unavailable at prediction time enters training or evaluation.

Examples:
- Scaling the entire dataset before splitting.
- Using future measurements to predict the past.
- Including a feature created after the event being predicted.
- Placing near-duplicate or same-subject records in both training and test sets.

Use a preprocessing pipeline fitted only on training data, then apply it unchanged to validation, test and production inputs.

### 6.8 Data augmentation

Augmentation creates modified examples to improve robustness. Examples include image crops, flips, brightness changes, audio shifts or carefully designed noise.

Augmentations must preserve the correct label and reflect realistic variations. For time-series data, transformations should respect the signal's physical meaning.

---

## 7. Training, loss functions and optimisation

### 7.1 A simple model

For one input feature, linear regression is:

\[
\hat y = wx+b
\]

For \(n\) features:

\[
\hat y = \sum_{i=1}^{n} w_i x_i+b
\]

The model learns the weights \(w_i\) and bias \(b\).

### 7.2 Loss functions

A loss function quantifies how poorly the model's predictions match the targets.

**Mean Squared Error (MSE)** — common for regression:

\[
MSE=\frac{1}{N}\sum_{i=1}^{N}(y_i-\hat y_i)^2
\]

**Mean Absolute Error (MAE):**

\[
MAE=\frac{1}{N}\sum_{i=1}^{N}|y_i-\hat y_i|
\]

**Binary cross-entropy** — common for binary classification:

\[
L=-\frac{1}{N}\sum_{i=1}^{N}
\left[y_i\log(p_i)+(1-y_i)\log(1-p_i)\right]
\]

where \(y_i\in\{0,1\}\) and \(p_i\) is the predicted probability of class 1.

**Categorical cross-entropy** is commonly used for mutually exclusive multiclass classification with a softmax output.

The loss used for optimisation and the metrics reported to users need not be the same.

### 7.3 Gradient descent

Gradient descent updates parameters in the direction that locally decreases the loss:

\[
\theta_{t+1}=\theta_t-\alpha\nabla_{\theta}L(\theta_t)
\]

where:
- \(\theta\) represents model parameters.
- \(L\) is the loss.
- \(\nabla_\theta L\) is the gradient.
- \(\alpha\) is the learning rate.

A learning rate that is too large may cause unstable updates; one that is too small may make training slow.

### 7.4 Backpropagation

Backpropagation calculates gradients of a neural network's loss with respect to its parameters using the chain rule.

A typical training step:
1. Forward propagation computes predictions.
2. The loss function measures error.
3. Backpropagation calculates gradients.
4. The optimiser updates parameters.
5. The process repeats over batches and epochs.

Backpropagation computes gradients; the optimiser uses those gradients to update parameters. They are not the same operation.

### 7.5 Epoch, batch and iteration

- **Epoch:** One complete pass through the training dataset.
- **Batch:** A subset of samples processed together.
- **Iteration / step:** One parameter update.

If there are 1,000 training samples, batch size is 100 and the final batch is not dropped, there are 10 updates per epoch. Across 10 epochs, there are 100 updates.

### 7.6 Optimisers

| Optimiser | Idea |
|---|---|
| Batch gradient descent | Computes an update using the full training set |
| Stochastic gradient descent (SGD) | Uses one sample per update |
| Mini-batch SGD | Uses a subset of samples per update |
| Momentum | Smooths updates using accumulated gradient direction |
| RMSProp | Adapts step sizes using a moving average of squared gradients |
| Adam | Combines momentum-like and adaptive step-size estimates |

### 7.7 Regularisation

Regularisation discourages overly complex models.

L1 penalty:

\[
L_{total}=L_{data}+\lambda\sum_i|w_i|
\]

L2 penalty:

\[
L_{total}=L_{data}+\lambda\sum_iw_i^2
\]

L1 can encourage sparse weights; L2 discourages large weights. The coefficient \(\lambda\) controls penalty strength.

Other techniques include dropout, early stopping, data augmentation and reducing model complexity.

---

## 8. Major ML algorithms

### 8.1 Supervised algorithms

| Algorithm | Core idea | Typical use |
|---|---|---|
| Linear Regression | Fits a linear relationship | Continuous-value prediction |
| Logistic Regression | Models class probabilities | Binary or multiclass classification |
| Decision Tree | Splits data using feature-based rules | Interpretable classification/regression |
| Random Forest | Aggregates many decision trees | Robust tabular prediction |
| Support Vector Machine (SVM) | Finds a maximum-margin decision boundary | Classification and regression |
| K-Nearest Neighbours (KNN) | Predicts from nearby training examples | Similarity-based classification |
| Naive Bayes | Applies Bayes' theorem with conditional-independence assumptions | Text classification |
| Gradient Boosting | Builds an ensemble sequentially | Strong tabular-data baselines |
| XGBoost / LightGBM / CatBoost | Optimised gradient-boosted tree systems | Structured/tabular data |

### 8.2 Unsupervised algorithms

| Algorithm | Core idea | Typical use |
|---|---|---|
| K-Means | Assigns observations to K centroids | Clustering |
| Hierarchical clustering | Builds nested clusters | Similarity exploration |
| DBSCAN | Finds dense regions and labels sparse points as noise | Clustering with irregular shapes |
| PCA | Finds directions of high variance | Dimensionality reduction |
| Autoencoder | Learns to reconstruct inputs through a compressed representation | Representation learning and anomaly detection |

### 8.3 Reinforcement-learning algorithms

- **Q-Learning:** Learns action values using rewards and estimated future values.
- **SARSA:** An on-policy temporal-difference learning method.
- **DQN:** Uses a neural network to approximate action-value functions.
- **Policy Gradient:** Optimises a policy directly.
- **Actor-Critic:** Combines a policy (actor) with a value estimator (critic).

### 8.4 Ensemble learning

Ensemble methods combine predictions from multiple models.

- **Bagging:** Trains models on sampled datasets and aggregates predictions. Random Forest is a common example.
- **Boosting:** Trains models sequentially so later models improve on earlier errors.
- **Stacking:** Feeds predictions from base models into a meta-model.

---

## 9. Neural networks and deep learning

### 9.1 Artificial neural network (ANN)

A feed-forward neural network commonly contains:
1. Input layer.
2. One or more hidden layers.
3. Output layer.

A neuron computes:

\[
z=\sum_{i=1}^{n}w_i x_i+b
\]

\[
a=f(z)
\]

where \(f\) is an activation function.

For a layer in matrix notation:

\[
\mathbf{a}=f(W\mathbf{x}+\mathbf{b})
\]

### 9.2 Activation functions

Activation functions introduce non-linearity.

| Function | Formula | Typical role |
|---|---|---|
| Sigmoid | \(1/(1+e^{-x})\) | Binary output probability |
| Tanh | \(\tanh(x)\) | Some recurrent/hidden layers |
| ReLU | \(\max(0,x)\) | Common hidden-layer activation |
| Leaky ReLU | \(\max(\beta x,x)\), for small \(\beta>0\) | Avoids zero gradient on all negative inputs |
| Softmax | \(e^{z_i}/\sum_j e^{z_j}\) | Multiclass probability distribution |

Softmax outputs are non-negative and sum to one. They are often interpreted as class probabilities, but calibration still matters.

### 9.3 Major neural-network architectures

| Architecture | Main strength | Example |
|---|---|---|
| MLP / feed-forward ANN | General numerical relationships | Tabular prediction |
| CNN | Local spatial patterns | Image classification |
| RNN | Sequential processing | Time-series and sequence tasks |
| LSTM | Gated memory for longer dependencies | Speech and sequence modelling |
| GRU | Gated recurrent model with fewer gates than LSTM | Sequence modelling |
| Transformer | Attention-based sequence modelling | Language and multimodal models |
| Autoencoder | Learns a compressed representation | Reconstruction and anomaly detection |
| GAN | Generator and discriminator trained adversarially | Synthetic-data generation |

### 9.4 CNN

A Convolutional Neural Network commonly uses:
- **Convolution:** Applies learned filters to extract local patterns.
- **Activation:** Adds non-linearity.
- **Pooling / downsampling:** Reduces spatial dimensions.
- **Classification or regression head:** Produces the final output.

CNNs can learn features such as edges, textures, shapes and object-level patterns.

### 9.5 RNN, LSTM and GRU

Recurrent architectures process sequences while maintaining a hidden state. LSTM and GRU use gates to control information flow and can model longer dependencies than a basic RNN in many settings.

They remain useful concepts even though Transformers dominate many modern language applications.

### 9.6 Transformers and attention

Scaled dot-product attention is:

\[
Attention(Q,K,V)=
Softmax\left(\frac{QK^T}{\sqrt{d_k}}\right)V
\]

where:
- \(Q\): queries,
- \(K\): keys,
- \(V\): values,
- \(d_k\): key-vector dimension.

Attention lets a model compute context-dependent combinations of information. Transformers use multiple attention heads and feed-forward layers, together with positional information.

---

## 10. Generative AI and large language models

### 10.1 Generative AI

Generative models learn patterns in training data and generate new samples.

| Modality | Examples |
|---|---|
| Text | Explanations, summaries, dialogue and code |
| Images | Illustrations, product concepts and artwork |
| Audio | Speech, sound effects and music |
| Video | Generated or transformed video clips |
| 3D | Shapes, scenes and assets |

Different model families use different generation mechanisms. Autoregressive models predict elements sequentially; diffusion models learn to generate data by reversing a noise-corruption process; GANs use adversarial training.

### 10.2 Large language models (LLMs)

An LLM is a language model trained on large text collections. Many current LLMs use Transformer architectures.

A simplified text-generation pipeline:

1. **Tokenisation:** Converts text into tokens.
2. **Embedding:** Maps tokens to vectors.
3. **Position information:** Represents token order or position.
4. **Transformer layers:** Process token representations using attention and feed-forward networks.
5. **Output projection:** Produces scores (logits) for possible next tokens.
6. **Decoding:** Selects a token according to a decoding strategy.
7. **Autoregressive generation:** Repeats the process using the generated context.

An autoregressive factorisation is:

\[
P(x_1,\ldots,x_n)=\prod_{t=1}^{n}P(x_t\mid x_1,\ldots,x_{t-1})
\]

The model estimates a distribution over the next token given previous context.

### 10.3 Important LLM terms

| Term | Meaning |
|---|---|
| Token | Unit of text processed by the model |
| Embedding | Vector representation of a token or item |
| Context window | Maximum input context the model can handle |
| Prompt | Instructions and input supplied to a model |
| System instruction | High-level behaviour guidance supplied to a model |
| Temperature | Sampling parameter controlling output randomness |
| Fine-tuning | Further training a pretrained model on a dataset |
| Quantisation | Representing weights/activations with lower numerical precision |
| Hallucination | Plausible-sounding output that is false or unsupported |
| Tool calling | Model requests an external function or service |
| Multimodal model | Processes or generates more than one modality |

### 10.4 RAG — Retrieval-Augmented Generation

RAG combines information retrieval with generation.

~~~mermaid
flowchart TD
    A[Documents / knowledge sources] --> B[Extract and clean]
    B --> C[Split into chunks]
    C --> D[Create embeddings]
    D --> E[Vector or hybrid index]
    Q[User query] --> QE[Query representation and retrieval]
    QE --> E
    E --> R[Relevant passages]
    R --> P[Prompt with retrieved context]
    Q --> P
    P --> L[LLM]
    L --> O[Answer with source references]
~~~

Key components:
- Document ingestion.
- Chunking.
- Embedding model.
- Vector or hybrid search index.
- Retrieval and optional reranking.
- Prompt construction.
- Generation.
- Citation or grounding checks.

RAG does not automatically guarantee factual answers. Retrieval quality, source quality, chunking, prompt design and verification all matter.

### 10.5 RAG vs fine-tuning

| RAG | Fine-tuning |
|---|---|
| Retrieves external information at query time | Updates model parameters during additional training |
| Useful for changing or private knowledge | Useful for adapting behaviour, format or task patterns |
| Knowledge can be updated by changing the index | New knowledge may require another training run |
| Adds retrieved context to the prompt | Changes the model itself |

They can be combined. Fine-tuning is not a substitute for a current, well-maintained knowledge source.

### 10.6 Image generation and diffusion models

A common diffusion-model idea:
1. Add noise to training examples according to a noise schedule.
2. Train a network to predict or remove noise.
3. At generation time, start from noise and iteratively denoise toward a sample.

Text-to-image systems also encode the prompt and condition generation on its representation. Actual systems may use latent diffusion to operate in a compressed latent space rather than directly on full-resolution pixels.

---

## 11. Evaluation and generalisation

### 11.1 Confusion matrix

For binary classification:

| | Predicted positive | Predicted negative |
|---|---:|---:|
| Actual positive | True Positive (TP) | False Negative (FN) |
| Actual negative | False Positive (FP) | True Negative (TN) |

- TP: correctly identified positive.
- TN: correctly identified negative.
- FP: negative example incorrectly labelled positive.
- FN: positive example incorrectly labelled negative.

### 11.2 Classification metrics

**Accuracy**

\[
Accuracy=\frac{TP+TN}{TP+TN+FP+FN}
\]

**Precision**

\[
Precision=\frac{TP}{TP+FP}
\]

Of the predicted positives, what fraction were actually positive?

**Recall / sensitivity**

\[
Recall=\frac{TP}{TP+FN}
\]

Of the actual positives, what fraction were detected?

**Specificity**

\[
Specificity=\frac{TN}{TN+FP}
\]

Of the actual negatives, what fraction were correctly identified?

**F1-score**

\[
F1=2\frac{Precision\cdot Recall}{Precision+Recall}
\]

**ROC-AUC:** Measures ranking/discrimination across classification thresholds. For heavily imbalanced problems, precision-recall curves and average precision can be more informative.

Accuracy alone can be misleading when classes are imbalanced. Always consider the cost of each error type.

### 11.3 Regression metrics

**MAE**

\[
MAE=\frac{1}{N}\sum_i|y_i-\hat y_i|
\]

**MSE**

\[
MSE=\frac{1}{N}\sum_i(y_i-\hat y_i)^2
\]

**RMSE**

\[
RMSE=\sqrt{MSE}
\]

**Coefficient of determination**

\[
R^2=1-\frac{\sum_i(y_i-\hat y_i)^2}{\sum_i(y_i-\bar y)^2}
\]

An \(R^2\) value is relative to a mean-prediction baseline and can be negative on held-out data. It is not automatically a percentage accuracy.

### 11.4 Overfitting and underfitting

**Overfitting:** The model learns training-specific details or noise and performs poorly on unseen data.

Possible remedies:
- More representative data.
- Simpler models.
- Regularisation.
- Dropout for neural networks.
- Data augmentation.
- Early stopping.
- Better validation design.

**Underfitting:** The model is too simple, poorly specified or insufficiently trained to capture the underlying relationship.

Possible remedies:
- More informative features.
- A more expressive model.
- Appropriate training.
- Less restrictive regularisation.

The goal is generalisation: good performance on data representative of the real use case.

### 11.5 Other failure modes

- **Class imbalance:** One class is much more common than another.
- **Data drift:** Input data distribution changes.
- **Concept drift:** The relationship between inputs and targets changes.
- **Distribution shift:** Production data differs from development data.
- **Poor calibration:** Predicted probabilities do not match observed frequencies.
- **Shortcut learning:** The model uses an accidental cue rather than the intended signal.
- **Label noise:** Training labels are incorrect or inconsistent.
- **Bias and fairness issues:** Performance differs undesirably across groups or conditions.

---

## 12. Deployment, inference and MLOps

Training is only one part of a usable AI system.

### 12.1 Training vs inference

| Training | Inference |
|---|---|
| Learns model parameters | Uses learned parameters |
| Uses training examples and targets (for supervised learning) | Uses new inputs |
| Computes loss and gradients | Normally does not update weights |
| Usually more computationally intensive | Often faster, but depends on model and workload |
| Produces a trained model | Produces predictions or generated outputs |

### 12.2 Deployment patterns

| Pattern | Example |
|---|---|
| Batch processing | Score a large dataset overnight |
| REST API | A web application sends data to a model service |
| Cloud deployment | Model runs on a managed server |
| Edge deployment | Inference runs near the data source |
| Mobile deployment | Model runs on a phone |
| Embedded deployment | Model runs on a microcontroller or specialised processor |
| Local desktop application | Model runs on the user's own computer |

### 12.3 Important deployment terms

- **Latency:** Time taken to produce an output.
- **Throughput:** Number of requests or samples processed per unit time.
- **Scalability:** Ability to handle more workload.
- **Availability:** Whether the service is accessible when required.
- **Quantisation:** Reduces numerical precision to lower memory or compute cost, often with a quality trade-off.
- **Pruning:** Removes less useful model components or weights.
- **Distillation:** Trains a smaller student model to imitate a larger teacher model.
- **Serialization:** Saves model parameters and required metadata.
- **Monitoring:** Tracks service health and model behaviour.

### 12.4 MLOps

MLOps applies software-engineering and operational practices to ML systems.

Typical activities:
- Version code, data and model artifacts.
- Track experiments and hyperparameters.
- Build reproducible preprocessing and training pipelines.
- Test model and data changes.
- Automate deployment where appropriate.
- Monitor latency, failures, drift and quality.
- Maintain rollback and retraining procedures.

A deployed model should include its preprocessing steps, expected input schema, output interpretation and version information—not just a weight file.

### 12.5 Responsible and secure AI

A production system should consider:
- Privacy and data minimisation.
- Consent and data rights.
- Security of model endpoints and stored data.
- Explainability appropriate to the use case.
- Bias and performance across relevant conditions.
- Human review for consequential decisions.
- Robustness and safe failure behaviour.
- Provenance and licensing of training and generated content.

For safety-critical systems, ML should not silently replace independent protection mechanisms without a rigorous safety case.

---

## 13. Mathematical reference

These equations form a useful introductory reference.

### 13.1 Statistics

Mean:

\[
\mu=\frac{1}{N}\sum_{i=1}^{N}x_i
\]

Population variance:

\[
\sigma^2=\frac{1}{N}\sum_{i=1}^{N}(x_i-\mu)^2
\]

Population standard deviation:

\[
\sigma=\sqrt{\sigma^2}
\]

Covariance:

\[
Cov(X,Y)=E[(X-\mu_X)(Y-\mu_Y)]
\]

Correlation coefficient:

\[
\rho_{XY}=\frac{Cov(X,Y)}{\sigma_X\sigma_Y}
\]

Correlation measures linear association; it does not establish causation.

### 13.2 Probability

Conditional probability:

\[
P(A\mid B)=\frac{P(A\cap B)}{P(B)}
\]

Bayes' theorem:

\[
P(A\mid B)=\frac{P(B\mid A)P(A)}{P(B)}
\]

### 13.3 Linear algebra

A feature vector:

\[
\mathbf{x}=[x_1,x_2,\ldots,x_n]^T
\]

A linear layer:

\[
\mathbf{z}=W\mathbf{x}+\mathbf{b}
\]

A neural-network layer:

\[
\mathbf{a}=f(W\mathbf{x}+\mathbf{b})
\]

### 13.4 Optimisation

Gradient descent:

\[
\theta_{t+1}=\theta_t-\alpha\nabla_\theta L
\]

### 13.5 Regression and classification

Linear regression:

\[
\hat y=wx+b
\]

Sigmoid:

\[
\sigma(z)=\frac{1}{1+e^{-z}}
\]

Softmax:

\[
P(y=i)=\frac{e^{z_i}}{\sum_j e^{z_j}}
\]

### 13.6 Neural networks and attention

Neuron:

\[
a=f\left(\sum_iw_ix_i+b\right)
\]

Scaled dot-product attention:

\[
Attention(Q,K,V)=Softmax\left(\frac{QK^T}{\sqrt{d_k}}\right)V
\]

### 13.7 Signal-processing features useful in ECE

For \(N\) discrete samples \(x[n]\), RMS is:

\[
X_{RMS}=\sqrt{\frac{1}{N}\sum_{n=0}^{N-1}x[n]^2}
\]

Peak-to-peak value:

\[
X_{pp}=X_{max}-X_{min}
\]

Discrete Fourier transform:

\[
X[k]=\sum_{n=0}^{N-1}x[n]e^{-j2\pi kn/N}
\]

The DFT represents a finite discrete signal in terms of frequency components. In practical applications, sampling rate, windowing, leakage and frequency resolution matter.

---

## 14. Tools and practical learning stack

| Tool | Typical role |
|---|---|
| Python | General-purpose ML programming |
| NumPy | Arrays and numerical operations |
| Pandas | Tabular data manipulation |
| Matplotlib | Plotting |
| Seaborn | Statistical visualisation |
| Scikit-learn | Classical ML, preprocessing and evaluation |
| PyTorch | Deep-learning framework |
| TensorFlow / Keras | Deep-learning framework and high-level APIs |
| Jupyter | Interactive notebooks |
| OpenCV | Image and video processing |
| Hugging Face | Models, datasets and ML libraries |
| ONNX | Model exchange format and interoperability |
| FastAPI | Building model-serving APIs |
| Docker | Packaging applications and dependencies |
| MLflow | Experiment tracking and model lifecycle tools |

### Suggested practical order

1. Python fundamentals.
2. NumPy, Pandas and plotting.
3. Statistics and data preparation.
4. Scikit-learn: regression, classification and clustering.
5. Model evaluation and validation.
6. PyTorch or TensorFlow/Keras.
7. CNNs, sequence models and Transformers.
8. LLMs, embeddings and RAG.
9. APIs, deployment and monitoring.

Start with classical ML before deep learning. It teaches the core workflow without requiring large datasets or expensive hardware.

---

## 15. ECE example: Motor condition monitoring

Consider a system that identifies whether an induction motor is operating normally or showing signs of a fault.

### Step 1 — Define the task

Predict a motor condition from measured electrical and mechanical signals. Decide whether the task is:
- Binary classification (normal/fault).
- Multiclass classification (bearing fault, imbalance, misalignment, etc.).
- Anomaly detection when labelled fault examples are scarce.
- Regression when predicting a continuous quantity such as temperature or remaining useful life.

### Step 2 — Acquire data

Possible signals:
- Stator current and voltage.
- Vibration.
- Temperature.
- Rotational speed.
- Load or torque.
- Timestamp and operating condition.

Use calibrated sensors and record sampling rates and operating conditions.

### Step 3 — Preprocess and segment

- Check missing or corrupted readings.
- Apply suitable filtering where justified.
- Divide continuous signals into windows.
- Preserve the time relationship.
- Label windows using reliable diagnostic information.

### Step 4 — Extract features

Time-domain features:
- Mean and standard deviation.
- RMS.
- Peak and peak-to-peak amplitude.
- Skewness and kurtosis.

Frequency-domain features:
- Dominant spectral peaks.
- Band energy.
- Harmonic content.
- Sideband-related features where relevant to the motor and fault mechanism.

RMS:

\[
x_{RMS}=\sqrt{\frac{1}{N}\sum_{n=0}^{N-1}x[n]^2}
\]

DFT:

\[
X[k]=\sum_{n=0}^{N-1}x[n]e^{-j2\pi kn/N}
\]

### Step 5 — Split correctly

Keep measurements from the same motor, test run or time period together where needed. Otherwise, near-identical windows can appear in both training and test sets and exaggerate performance.

### Step 6 — Train candidate models

Start with:
- Logistic Regression.
- Decision Tree.
- Random Forest.
- SVM.
- A small neural network.

Compare them using the same validation protocol.

### Step 7 — Evaluate

Use a confusion matrix, precision, recall, F1-score and, if useful, ROC-AUC or precision-recall analysis.

In fault detection, missing a real fault can be more costly than raising a false alarm. The operating threshold should reflect the application's risk and inspection capacity.

### Step 8 — Deploy

The model might run on a PC, industrial edge computer or embedded platform, depending on model size, latency, memory and power requirements.

~~~mermaid
flowchart TD
    A[Motor and sensors] --> B[Data acquisition]
    B --> C[Filtering, segmentation and features]
    C --> D[Trained ML model]
    D --> E{Predicted condition}
    E -->|Normal| F[Continue monitoring]
    E -->|Potential fault| G[Alert and request inspection]
    F --> H[Log new observations]
    G --> H
    H --> I[Monitor model quality]
~~~

**Safety note:** An ML prediction should not be the only protection for a safety-critical motor. Retain appropriately designed independent electrical and mechanical protection.

---

## 16. How these concepts map to Kestrel

A creative AI workspace can combine several pretrained models and deterministic software components. Not every component is itself an ML model.

| System component | AI/ML concept | What happens |
|---|---|---|
| Local LLM runtime | Language-model inference | Generates or transforms text using a pretrained model |
| Research/search service | Information retrieval | Finds relevant documents or web information |
| Retrieved context supplied to an LLM | RAG, when implemented as a grounded generation flow | Provides retrieved context to support a response |
| Image-generation service | Generative deep learning | Generates images from prompts and conditions |
| Text-to-speech engine | Speech synthesis | Converts text into audio |
| Speech-recognition model | Speech recognition | Converts audio into text |
| Orchestrator | Application logic / agent workflow | Routes tasks and coordinates components |
| Python processing scripts | Deterministic software | Validate, transform and organise outputs |
| Video composition and FFmpeg | Media engineering | Assemble and process media |

### Important distinctions

- Calling a pretrained LLM is **inference**, not training a new LLM.
- Running a pretrained image model is **generation/inference**, not necessarily model training.
- A search service by itself is retrieval. It becomes part of a RAG pipeline when retrieved material is passed into a generation model as context.
- An agent or orchestrator may use AI models, but routing, validation and workflow control can be ordinary deterministic code.
- A generated script, image or voice track should still go through quality checks and human review.

This distinction helps explain how an AI product can be sophisticated without training every model from scratch.

---

## 17. Quick glossary

| Term | Short definition |
|---|---|
| Dataset | Collection of examples |
| Sample | One observation |
| Feature | Model input |
| Label | Desired supervised-learning output |
| Model | Learned mapping or representation |
| Parameter | Value learned by the model |
| Hyperparameter | Configuration controlling training or model structure |
| Loss | Training objective measuring error |
| Optimiser | Updates learnable parameters |
| Epoch | One complete pass through training data |
| Batch | Subset processed together |
| Iteration | One update step |
| Learning rate | Step size used by an optimiser |
| Regression | Predicting a continuous value |
| Classification | Predicting a category |
| Clustering | Grouping similar data |
| Inference | Running a trained model |
| Overfitting | Learning training-specific noise or detail |
| Underfitting | Failing to learn useful patterns |
| Regularisation | Controlling model complexity |
| Feature engineering | Constructing useful inputs |
| Embedding | Vector representation |
| Token | Unit processed by a language model |
| Attention | Mechanism for combining context-dependent information |
| Fine-tuning | Further training a pretrained model |
| RAG | Retrieval-Augmented Generation |
| Quantisation | Lower-precision model representation |
| Latency | Time taken to respond |
| Throughput | Work processed per unit time |
| Data drift | Change in input-data distribution |
| Concept drift | Change in the input-to-target relationship |
| MLOps | Engineering and operations practices for ML systems |

---

## 18. Learning path and references

### A practical study sequence

**Foundation**
1. AI vs ML vs DL.
2. Supervised, unsupervised, self-supervised and reinforcement learning.
3. Features, labels, datasets and model terminology.
4. Statistics, probability and linear algebra basics.

**Core ML**
5. Data cleaning, scaling and encoding.
6. Regression and classification.
7. Loss functions and gradient descent.
8. Train/validation/test splits and data leakage.
9. Metrics, confusion matrices and generalisation.

**Deep learning**
10. Neurons, layers and activation functions.
11. Backpropagation and optimisers.
12. CNNs and sequence models.
13. Transformers and attention.

**Modern AI systems**
14. LLMs and tokenisation.
15. Embeddings, retrieval and RAG.
16. Generative image/audio/video models.
17. Inference, deployment, monitoring and MLOps.

### Recommended references

- [Google Machine Learning Crash Course](https://developers.google.com/machine-learning/crash-course) — structured introductory ML lessons and exercises.
- [Scikit-learn User Guide](https://scikit-learn.org/stable/user_guide.html) — classical ML, preprocessing, model selection and evaluation.
- [PyTorch Tutorials](https://pytorch.org/tutorials/) — practical deep-learning workflows.
- [TensorFlow Tutorials](https://www.tensorflow.org/tutorials) — neural-network and ML examples.
- [Hugging Face Course](https://huggingface.co/learn) — Transformers, tokenisers, datasets and modern language-model tooling.
- [Google's ML Glossary](https://developers.google.com/machine-learning/glossary) — concise terminology reference.
- [Attention Is All You Need](https://arxiv.org/abs/1706.03762) — foundational Transformer paper.
- [Dive into Deep Learning](https://d2l.ai/) — an interactive, mathematically grounded deep-learning textbook.

---

## Final mental model

The whole discipline can be summarised as:

1. **Define a problem** worth solving.
2. **Collect and understand data** relevant to that problem.
3. **Prepare the data** without leaking information.
4. **Choose a model** appropriate to the task and constraints.
5. **Train it** by optimising a loss function.
6. **Evaluate it** on data it has not used for learning or tuning.
7. **Deploy it** where predictions or generated outputs are needed.
8. **Monitor it** and maintain it as data and requirements change.

The central idea is not simply to make a model produce an output. It is to build a reliable system whose outputs are useful, measurable, maintainable and appropriate for the real-world problem.
