# AI & Machine Learning — Deep Dive and Worked Examples

> Companion to [AI/ML Complete Guide](./AI_ML_Complete_Guide.md). This volume expands model training, data preparation, neural networks, CNNs/CAEs, evaluation, and deployment with equations and hand-worked examples.

## Contents
1. Complete model-training workflow
2. Data preparation and feature engineering
3. Training mathematics and optimisation
4. Neural networks from first principles
5. Backpropagation worked example
6. Convolutional neural networks (CNNs)
7. Convolutional autoencoders (CAEs)
8. Other neural architectures
9. Evaluation and model improvement
10. Deployment and MLOps
11. ECE worked mini-project
12. Formula sheet and problem-solving method

---

## 1. Complete model-training workflow

Training is the process of adjusting a model's trainable parameters so that its predictions minimise a chosen objective while retaining the ability to generalise to unseen data.

### 1.1 End-to-end lifecycle

1. **Define the problem:** specify the prediction target, users, constraints, and measurable success criteria.
2. **Collect data:** obtain representative measurements, labels, metadata, and provenance.
3. **Audit data:** inspect units, ranges, missing values, duplicates, class balance, sensor faults, and label quality.
4. **Split data:** create training, validation, and test partitions using a strategy appropriate to the data.
5. **Preprocess:** fit transformations on training data only; reuse those fitted transformations on validation, test, and production data.
6. **Establish a baseline:** compare against a simple rule, majority-class predictor, linear model, or existing process.
7. **Choose a model:** consider data structure, sample size, interpretability, latency, memory, and deployment hardware.
8. **Train:** perform forward computation, calculate loss, backpropagate gradients, and update parameters.
9. **Validate and tune:** choose architecture and hyperparameters using validation data.
10. **Test:** evaluate the selected model on held-out test data.
11. **Package and deploy:** save the model together with preprocessing, label mappings, configuration, and dependencies.
12. **Monitor:** track input quality, latency, errors, drift, and real-world outcomes.

### 1.2 What happens in one training step?

For a mini-batch of inputs X and targets Y:

\[
X \xrightarrow{\text{forward pass}} \hat Y
\xrightarrow{\text{loss}} L(\hat Y,Y)
\xrightarrow{\text{backward pass}} \nabla_\theta L
\xrightarrow{\text{optimiser}} \theta_{\text{new}}
\]

Here, θ represents all trainable parameters, such as neural-network weights and biases.

A **training step** normally processes one mini-batch and updates parameters once. An **epoch** is one complete pass through the training set. With N examples and batch size B:

\[
S=\left\lceil\frac{N}{B}\right\rceil
\]

For 10,000 examples and batch size 100, there are 100 updates per epoch. Ten epochs give about 1,000 updates.

### 1.3 Training, validation, and test sets

- **Training set:** used to calculate gradients and update parameters.
- **Validation set:** used to select hyperparameters, thresholds, and checkpoints.
- **Test set:** held back until final evaluation to estimate performance on unseen data.

A 70/15/15 split is one possible starting point, not a universal rule. For time series, random shuffling can leak future information; use chronological splits. If multiple records come from the same motor, patient, or recording session, group related records together when the goal is generalisation to new groups.

### 1.4 Parameters versus hyperparameters

| Learned parameters | Chosen hyperparameters |
|---|---|
| Weights and biases | Learning rate |
| Regression coefficients | Batch size |
| Neural-network filters | Number of layers/units |
| Embedding values | Regularisation strength |
| Tree split values | Tree depth / number of trees |

The optimiser changes parameters. A tuning procedure chooses hyperparameters.

### 1.5 Training loop

    initialise parameters θ
    for each epoch:
        shuffle training examples when appropriate
        for each mini-batch (X,Y):
            predictions = model.forward(X)
            loss = loss_function(predictions,Y)
            gradients = backpropagate(loss,θ)
            θ = optimiser.update(θ,gradients)
        evaluate on validation set
        save checkpoint if validation criterion improves
    restore selected checkpoint
    evaluate once on held-out test set

Record random seeds, data versions, preprocessing configuration, software versions, and checkpoints to make experiments reproducible.

---

## 2. Data preparation and feature engineering

A model can only learn patterns represented reliably in its inputs. Poor preparation can make a sophisticated model worse than a simple baseline.

### 2.1 Rows, features, and labels

A tabular row usually represents one observation; a column represents one variable.

| Motor | RMS vibration (mm/s) | Temperature (°C) | Load (%) | Label |
|---|---:|---:|---:|---|
| A | 1.2 | 48 | 40 | Healthy |
| B | 5.8 | 79 | 75 | Fault |
| C | 1.5 | 51 | 45 | Healthy |

Vibration, temperature, and load are features. The label is the supervised-learning target. A motor identifier is usually metadata rather than a meaningful predictive feature; including it can encourage memorisation.

### 2.2 Missing values

First investigate why a value is missing. A missing sensor reading may indicate a communication fault and may itself be informative.

Common approaches:
- remove a small number of unusable rows only when justified;
- impute numeric values with training-set median or mean;
- impute categorical values with mode or an explicit Unknown category;
- add a missingness indicator when missingness may matter;
- use time-aware interpolation only when physically justified.

Mean imputation:

\[
\mu_x=\frac{1}{n}\sum_{i=1}^{n}x_i
\]

Median imputation is more robust to extreme values. Calculate imputation values using training data only, then reuse them unchanged.

### 2.3 Scaling and normalisation

Features with very different numerical scales can make optimisation difficult.

**Min–max scaling to [0,1]:**

\[
x'=\frac{x-x_{\min}}{x_{\max}-x_{\min}}
\]

If training temperatures range from 20°C to 100°C, a reading of 60°C becomes (60−20)/(100−20) = 0.5.

**Standardisation:**

\[
z=\frac{x-\mu}{\sigma}
\]

If mean vibration is 3 mm/s, standard deviation is 2 mm/s, and a reading is 5 mm/s, z = 1.

Use training-set minima, maxima, means, and standard deviations for later partitions. An incoming value outside the training range can legitimately scale below 0 or above 1; clipping it automatically may hide distribution shift.

### 2.4 Categorical encoding

One-hot encoding converts categories into binary columns:

| Mode | Idle | Normal | Overload |
|---|---:|---:|---:|
| Idle | 1 | 0 | 0 |
| Normal | 0 | 1 | 0 |
| Overload | 0 | 0 | 1 |

Ordinal encoding is suitable when categories have a real order (low, medium, high). Avoid assigning arbitrary integers to unordered categories because that implies a numerical relationship that may not exist.

### 2.5 Outliers and noisy measurements

An outlier may be a sensor error, data-entry error, rare valid operating condition, or the fault the model is supposed to detect. Investigate before deleting.

For first and third quartiles Q1 and Q3:

\[
IQR=Q_3-Q_1
\]

A common exploratory flag is below Q1−1.5IQR or above Q3+1.5IQR. This is a flag for investigation, not an automatic deletion rule.

### 2.6 Feature engineering for signals

For samples x₁,…,xN:

**Mean**
\[
\bar x=\frac{1}{N}\sum_{i=1}^{N}x_i
\]

**Root mean square**
\[
x_{\mathrm{RMS}}=\sqrt{\frac{1}{N}\sum_{i=1}^{N}x_i^2}
\]

**Population variance**
\[
\sigma^2=\frac{1}{N}\sum_{i=1}^{N}(x_i-\bar x)^2
\]

**Peak-to-peak**
\[
x_{pp}=x_{\max}-x_{\min}
\]

Other useful features include standard deviation, crest factor xpeak/xRMS, skewness, kurtosis, spectral peak frequencies, band power, and rolling statistics. These are useful for vibration monitoring, power electronics, communications, and sensor analytics.

### 2.7 Data leakage

Leakage occurs when information unavailable at prediction time influences training or evaluation. Examples include:
- scaling the complete dataset before splitting;
- using future samples to predict an earlier event;
- including a variable calculated from the target;
- allowing overlapping windows from the same recording into both train and test;
- repeatedly tuning against the test set.

Split first, fit preprocessing on training data, and keep the test set untouched until final evaluation.

### 2.8 Class imbalance

Suppose 990 samples are healthy and 10 indicate a fault. A classifier that always predicts healthy achieves 99% accuracy but detects no faults.

Possible responses include class-weighted loss, training-only oversampling, careful undersampling, collecting more minority examples, and selecting a threshold based on false-negative and false-positive costs. Resampling must happen inside the training partition, not before the split.

---

## 3. Training mathematics and optimisation

### 3.1 Model, loss, and objective

A model is a parameterised function:

\[
\hat y=f_\theta(x)
\]

The empirical average loss is:

\[
J(\theta)=\frac{1}{N}\sum_{i=1}^{N}\mathcal L(f_\theta(x_i),y_i)
\]

With regularisation:

\[
J_{\mathrm{total}}(\theta)=J(\theta)+\lambda\Omega(\theta)
\]

λ controls the regularisation strength; Ω penalises undesirable complexity or large weights.

### 3.2 Common loss functions

**Mean squared error (regression):**

\[
L_{\mathrm{MSE}}=\frac{1}{N}\sum_i(y_i-\hat y_i)^2
\]

Targets [2,4], predictions [3,3]: squared errors are [1,1], so MSE = 1.

**Mean absolute error:**

\[
L_{\mathrm{MAE}}=\frac{1}{N}\sum_i|y_i-\hat y_i|
\]

For the same example, MAE = 1. MAE is less sensitive than MSE to large errors.

**Binary cross-entropy:**

\[
L=-\frac{1}{N}\sum_i[y_i\ln(p_i)+(1-y_i)\ln(1-p_i)]
\]

For a positive sample with p=0.8, loss = −ln(0.8) ≈ 0.2231. If the model assigns p=0.1 to the true positive class, loss = −ln(0.1) ≈ 2.3026.

**Categorical cross-entropy:**

\[
L=-\sum_{k=1}^{K}y_k\ln(p_k)
\]

For one-hot targets, only the probability assigned to the correct class contributes.

### 3.3 Gradient descent: worked example

Gradient descent updates parameters in the direction opposite the gradient:

\[
\theta_{t+1}=\theta_t-\eta\nabla_\theta J(\theta_t)
\]

Let:

\[
J(w)=(w-3)^2,\qquad \frac{dJ}{dw}=2(w-3)
\]

Start with w₀=0 and learning rate η=0.1.

- Gradient at 0: 2(0−3)=−6.
- Update: w₁=0−0.1(−6)=0.6.
- New loss: (0.6−3)²=5.76.
- Gradient at 0.6: 2(0.6−3)=−4.8.
- Update: w₂=0.6−0.1(−4.8)=1.08.
- New loss: (1.08−3)²=3.6864.

The parameter moves toward the minimum at w=3.

### 3.4 Batch, stochastic, and mini-batch gradient descent

- **Batch:** gradient uses the full training set per update.
- **Stochastic:** one example per update.
- **Mini-batch:** a small subset per update; widely used because it balances computational efficiency and gradient noise.

### 3.5 Optimisers

**Momentum:**

\[
v_t=\beta v_{t-1}+g_t,\qquad
\theta_{t+1}=\theta_t-\eta v_t
\]

where gₜ is the current gradient.

**RMSProp:**

\[
s_t=\rho s_{t-1}+(1-\rho)g_t^2
\]
\[
\theta_{t+1}=\theta_t-\frac{\eta}{\sqrt{s_t}+\epsilon}g_t
\]

**Adam:**

\[
m_t=\beta_1m_{t-1}+(1-\beta_1)g_t
\]
\[
v_t=\beta_2v_{t-1}+(1-\beta_2)g_t^2
\]
\[
\hat m_t=\frac{m_t}{1-\beta_1^t},\quad
\hat v_t=\frac{v_t}{1-\beta_2^t}
\]
\[
\theta_{t+1}=\theta_t-\eta\frac{\hat m_t}{\sqrt{\hat v_t}+\epsilon}
\]

Adam is a practical starting point, not a guarantee of best generalisation. SGD with momentum can also perform very well.

### 3.6 Learning rate, convergence, and regularisation

- Too high a learning rate can cause oscillation or divergence.
- Too low a rate can make training extremely slow.
- Schedules change the learning rate during training.
- Early stopping halts training when a validation metric stops improving.

L2 regularisation:

\[
J_{L2}=J+\lambda\sum_jw_j^2
\]

L1 regularisation:

\[
J_{L1}=J+\lambda\sum_j|w_j|
\]

L1 can encourage sparse weights; L2 discourages very large weights. Other tools include dropout, data augmentation, early stopping, and reducing model capacity.

---

## 4. Neural networks from first principles

### 4.1 Artificial neuron

For inputs x₁,…,xn:

\[
z=\sum_{i=1}^{n}w_ix_i+b=\mathbf w^T\mathbf x+b
\]
\[
a=\phi(z)
\]

xᵢ are features, wᵢ are weights, b is bias, z is the weighted sum, φ is the activation function, and a is the output.

**Numerical example:** x₁=2, x₂=1, w₁=0.5, w₂=−1, b=0.2.

\[
z=(0.5)(2)+(-1)(1)+0.2=0.2
\]

With ReLU, a=max(0,0.2)=0.2.

### 4.2 Activation functions

**Sigmoid**

\[
\sigma(z)=\frac{1}{1+e^{-z}},\qquad
\sigma'(z)=\sigma(z)(1-\sigma(z))
\]

Maps real values to (0,1), often used for a binary output probability. It can saturate at extreme values and produce small gradients.

**Tanh**

\[
\tanh(z)=\frac{e^z-e^{-z}}{e^z+e^{-z}},\qquad
\frac{d}{dz}\tanh(z)=1-\tanh^2(z)
\]

Maps to (−1,1).

**ReLU**

\[
ReLU(z)=\max(0,z)
\]

Derivative is 0 for negative inputs and 1 for positive inputs. It is widely used in hidden layers.

**Leaky ReLU**

\[
f(z)=\begin{cases}z,&z\geq0\\\alpha z,&z<0\end{cases}
\]

Allows a small gradient for negative inputs.

**Softmax for K classes**

\[
p_k=\frac{e^{z_k}}{\sum_{j=1}^{K}e^{z_j}}
\]

Probabilities are non-negative and sum to one. Implementations commonly subtract the maximum logit before exponentiation for numerical stability.

### 4.3 Dense layers in matrix form

\[
\mathbf z^{(l)}=W^{(l)}\mathbf a^{(l-1)}+\mathbf b^{(l)}
\]
\[
\mathbf a^{(l)}=\phi(\mathbf z^{(l)})
\]

A network composes these operations layer after layer. Matrix operations allow efficient processing of many neurons and samples.

### 4.4 Forward-pass worked example

A two-input, two-hidden-neuron, one-output network uses sigmoid activations.

Inputs: x₁=1, x₂=2.

Hidden neuron 1:

\[
z_1=(0.1)(1)+(0.2)(2)=0.5,\quad a_1=\sigma(0.5)\approx0.6225
\]

Hidden neuron 2:

\[
z_2=(-0.1)(1)+(0.1)(2)=0.1,\quad a_2=\sigma(0.1)\approx0.5250
\]

Output weights are 0.3 and −0.2, with output bias 0.1:

\[
z_o=(0.3)(0.6225)+(-0.2)(0.5250)+0.1\approx0.1818
\]
\[
\hat y=\sigma(0.1818)\approx0.5453
\]

If target y=1, binary cross-entropy is −ln(0.5453) ≈ 0.606. This is the forward pass; training then computes gradients and updates weights.

### 4.5 Choosing an output layer

| Task | Output | Typical loss |
|---|---|---|
| Regression | Linear neuron | MSE or MAE |
| Binary classification | One sigmoid unit | Binary cross-entropy |
| Single-label multi-class | K softmax units | Categorical cross-entropy |
| Multi-label classification | K independent sigmoid units | Binary cross-entropy per label |

Do not use softmax for multi-label tasks where several classes may be true simultaneously.

---

## 5. Backpropagation: complete numerical example

Backpropagation applies the chain rule to calculate how each parameter affects loss. It computes gradients; the optimiser uses those gradients to update parameters.

### 5.1 Chain rule

\[
\frac{\partial L}{\partial w}
=
\frac{\partial L}{\partial a}
\frac{\partial a}{\partial z}
\frac{\partial z}{\partial w}
\]

For sigmoid a=σ(z), the derivative is a(1−a).

### 5.2 One-neuron binary classifier

One input x=1, target y=1, initial weight w=0.5, bias b=0, sigmoid output, learning rate η=0.1.

**Step 1 — Forward pass**

\[
z=wx+b=(0.5)(1)+0=0.5
\]
\[
a=\sigma(0.5)=0.622459
\]

**Step 2 — Loss**

\[
L=-[y\ln(a)+(1-y)\ln(1-a)]
=-\ln(0.622459)\approx0.474077
\]

**Step 3 — Derivative at output**

For sigmoid combined with binary cross-entropy:

\[
\frac{\partial L}{\partial z}=a-y
=0.622459-1=-0.377541
\]

**Step 4 — Gradients**

Since z=wx+b:

\[
\frac{\partial z}{\partial w}=x=1,\quad
\frac{\partial z}{\partial b}=1
\]

Therefore:

\[
\frac{\partial L}{\partial w}=-0.377541,\quad
\frac{\partial L}{\partial b}=-0.377541
\]

**Step 5 — Update**

\[
w_{\mathrm{new}}=0.5-0.1(-0.377541)=0.537754
\]
\[
b_{\mathrm{new}}=0-0.1(-0.377541)=0.037754
\]

The updated model raises its probability for this positive example. Training over both positive and negative examples learns a useful decision boundary.

### 5.3 Backpropagation through multiple layers

Define the error signal:

\[
\delta^{(l)}=\frac{\partial L}{\partial z^{(l)}}
\]

For a hidden layer:

\[
\delta^{(l)}
=
\left(W^{(l+1)T}\delta^{(l+1)}\right)
\odot\phi'(z^{(l)})
\]

where ⊙ is element-wise multiplication.

Gradients:

\[
\frac{\partial L}{\partial W^{(l)}}=
\delta^{(l)}a^{(l-1)T}
\]
\[
\frac{\partial L}{\partial b^{(l)}}=\delta^{(l)}
\]

For a batch, gradients are summed or averaged over examples according to the loss reduction convention.

### 5.4 Initialisation and gradient problems

If every neuron starts with identical weights, neurons in a layer can learn identical features. Random initialisation breaks this symmetry. Xavier/Glorot initialisation is commonly used with tanh-like activations; He initialisation is commonly used with ReLU-family activations.

Repeated multiplication by small derivatives can cause **vanishing gradients**; multiplication by large factors can cause **exploding gradients**. Remedies include suitable activations and initialisation, normalisation, residual connections, gradient clipping, and gated recurrent architectures.

---

## 6. Convolutional neural networks (CNNs)

CNNs exploit local structure and shared patterns in images and grid-like signals. A convolutional layer learns small filters (kernels) that slide across an input to create feature maps.

### 6.1 Why convolution?

A dense layer connects every input pixel to every neuron. This can create many parameters and ignores local relationships. Convolution uses a local receptive field, reuses filter weights at different positions, and can detect edges, corners, textures, and shapes. Deeper layers combine simple patterns into more complex features.

### 6.2 2-D convolution / cross-correlation

Most deep-learning libraries call the following operation convolution, although it is technically cross-correlation because the kernel is not flipped:

\[
Y(i,j)=\sum_{m=0}^{k_h-1}\sum_{n=0}^{k_w-1}
X(i+m,j+n)K(m,n)+b
\]

This is a single-channel valid operation with unit stride and no padding.

**Hand-worked example**

\[
X=\begin{bmatrix}
1&2&0&1\\
3&1&2&2\\
0&1&3&1\\
2&2&1&0
\end{bmatrix},
\quad
K=\begin{bmatrix}1&0\\0&-1\end{bmatrix}
\]

At the top-left position:

\[
(1)(1)+(2)(0)+(3)(0)+(1)(-1)=0
\]

At the top-middle:

\[
(2)(1)+(0)(0)+(1)(0)+(2)(-1)=0
\]

At the top-right:

\[
(0)(1)+(1)(0)+(2)(0)+(2)(-1)=-2
\]

Sliding the kernel across all valid positions gives:

\[
Y=\begin{bmatrix}
0&0&-2\\
2&-2&1\\
-2&0&3
\end{bmatrix}
\]

The filter responds to a particular local pattern. In a trained CNN, filter values are learned from data.

### 6.3 Output dimensions: kernel, stride, padding

For input height H, kernel K, padding P, and stride S:

\[
H_{\mathrm{out}}=
\left\lfloor\frac{H+2P-K}{S}\right\rfloor+1
\]

Similarly for width:

\[
W_{\mathrm{out}}=
\left\lfloor\frac{W+2P-K_w}{S_w}\right\rfloor+1
\]

Example: input 32×32, 3×3 kernel, stride 1, padding 1:

\[
H_{\mathrm{out}}=\lfloor(32+2-3)/1\rfloor+1=32
\]

So output is 32×32. With no padding it would be 30×30.

- **Valid padding:** no padding; output shrinks.
- **Same-style padding:** chosen to preserve spatial dimensions for stride 1.
- **Stride:** movement of the filter per step; larger stride reduces output size.

### 6.4 Multiple channels and filters

An RGB image has three input channels. Each filter spans all input channels; channel-wise results are summed and a bias is added.

For Cin input channels and Cout filters:

\[
\text{parameters}=K_hK_wC_{in}C_{out}+C_{out}
\]

Example: 3×3 kernel, 3 input channels, 16 output channels:

\[
3\times3\times3\times16+16=448
\]

trainable parameters.

### 6.5 Pooling: worked example

Max pooling reduces spatial dimensions. For 2×2 max pooling with stride 2:

\[
X=\begin{bmatrix}
1&3&2&0\\
4&6&1&2\\
0&2&5&3\\
1&1&7&4
\end{bmatrix}
\]

Take the maximum from each non-overlapping 2×2 region:

\[
Y=\begin{bmatrix}6&2\\2&7\end{bmatrix}
\]

Average pooling takes the average in each region. Pooling has no trainable filter weights; some modern CNNs use strided convolutions instead.

### 6.6 Typical CNN pipeline

\[
\text{Image}\rightarrow\text{Conv}\rightarrow\text{Activation}
\rightarrow\text{Pooling}\rightarrow\text{Conv blocks}
\rightarrow\text{Flatten/Global Average Pool}
\rightarrow\text{Dense}\rightarrow\text{Output}
\]

For example, a 28×28 grayscale digit image can enter a CNN with shape 28×28×1. Convolution and pooling layers learn features; a final layer produces 10 logits and softmax probabilities for digits 0–9. Categorical cross-entropy trains the model.

### 6.7 How CNN training works

The forward pass computes feature maps and predictions. Loss compares predictions with labels. Backpropagation calculates gradients for dense weights and convolution kernels. The optimiser updates them.

For a shared kernel weight, its gradient accumulates contributions from every output position where that weight was used. This is the mathematical reason a filter learns a pattern that can be useful at different image locations.

### 6.8 Important CNN variants

- **1-D CNN:** filters along time or sequence; useful for vibration, ECG, audio, and sensor streams.
- **3-D CNN:** filters over height, width, and time/depth; useful for video and volumetric data.
- **Depthwise-separable convolution:** performs per-channel spatial filtering followed by channel mixing; reduces computation in many mobile models.
- **Residual block:** shortcut addition, y=F(x)+x. Shapes must match or a projection is needed.
- **Batch normalisation:** normalises intermediate activations using batch statistics during training and running statistics at inference.

---

## 7. Convolutional autoencoders (CAEs)

An autoencoder learns a compressed representation of an input and reconstructs the input from it. A convolutional autoencoder uses convolutional layers and is well suited to images and spatial signals.

### 7.1 Encoder, latent code, decoder

\[
x\xrightarrow{\text{Encoder }f_\theta}z
\xrightarrow{\text{Decoder }g_\phi}\hat x
\]

- x: original image or signal.
- Encoder: extracts features and usually reduces spatial dimensions.
- z: latent representation.
- Decoder: reconstructs the input.
- x-hat: reconstructed output.

Ordinary reconstruction training does not require class labels: the input itself is the target.

### 7.2 Reconstruction losses

**Mean squared reconstruction error:**

\[
L_{\mathrm{MSE}}=\frac{1}{N}\sum_{i=1}^{N}(x_i-\hat x_i)^2
\]

**Mean absolute reconstruction error:**

\[
L_{\mathrm{MAE}}=\frac{1}{N}\sum_{i=1}^{N}|x_i-\hat x_i|
\]

For images, the sum may run over all pixels and channels and then be averaged over the image or batch. State the reduction convention.

### 7.3 Hand-worked reconstruction example

Original 2×2 grayscale image:

\[
X=\begin{bmatrix}1&0\\0&1\end{bmatrix}
\]

Reconstruction:

\[
\hat X=\begin{bmatrix}0.8&0.1\\0.2&0.9\end{bmatrix}
\]

Errors:

\[
X-\hat X=\begin{bmatrix}0.2&-0.1\\-0.2&0.1\end{bmatrix}
\]

Squared errors are 0.04, 0.01, 0.04, 0.01. Therefore:

\[
L_{\mathrm{MSE}}=\frac{0.04+0.01+0.04+0.01}{4}=0.025
\]

Training changes encoder and decoder weights to reduce this loss over many examples.

### 7.4 Example CAE shape flow

For a 64×64×1 input:

| Stage | Operation | Example output shape |
|---|---|---|
| Input | Grayscale image | 64×64×1 |
| Encoder 1 | 3×3 conv, 16 filters, stride 2, same padding | 32×32×16 |
| Encoder 2 | 3×3 conv, 32 filters, stride 2, same padding | 16×16×32 |
| Encoder 3 | 3×3 conv, 64 filters, stride 2, same padding | 8×8×64 |
| Latent | Feature tensor | 8×8×64 |
| Decoder 1 | Upsample ×2 + convolution | 16×16×32 |
| Decoder 2 | Upsample ×2 + convolution | 32×32×16 |
| Output | Upsample ×2 + 1-channel convolution | 64×64×1 |

These are illustrative dimensions, not a mandatory architecture. A dense bottleneck may be used when a single compact vector is required.

### 7.5 Decoder upsampling

Common methods:
- nearest-neighbour or bilinear upsampling followed by convolution;
- transposed convolution, which learns an upsampling operation.

Transposed convolution is not a true inverse of convolution. Output size depends on kernel, stride, padding, and output padding. Some combinations can create checkerboard artefacts; resize-convolution is one alternative.

### 7.6 CAE training steps

1. Collect representative images or signal windows; ordinary reconstruction training needs no class labels.
2. Normalise inputs consistently, for example to [0,1].
3. Pass input through encoder to obtain z.
4. Pass z through decoder to obtain x-hat.
5. Calculate reconstruction loss between x and x-hat.
6. Backpropagate through decoder and encoder.
7. Update trainable parameters.
8. Monitor validation loss and inspect reconstructions.
9. Save the model and preprocessing configuration.

### 7.7 Denoising autoencoder

A denoising autoencoder receives corrupted input x-tilde but targets the clean input x:

\[
\tilde x=x+\epsilon,\qquad
L=\|x-g_\phi(f_\theta(\tilde x))\|^2
\]

Noise may be Gaussian, salt-and-pepper, masking, or a realistic sensor-noise model. The aim is to learn robust features and recover meaningful structure.

### 7.8 CAEs for anomaly detection

Train mainly on healthy examples. At inference, calculate reconstruction error:

\[
e(x)=\frac{1}{N}\sum_i(x_i-\hat x_i)^2
\]

If e(x)>τ, flag the sample for review. Choose τ using validation data and the operational cost of false alarms versus missed faults. A CAE may reconstruct anomalies well too, so reconstruction error must be validated on realistic fault data. It is an anomaly score, not proof of a particular fault.

### 7.9 Autoencoder versus classifier

| Autoencoder | Classifier |
|---|---|
| Reconstructs input | Predicts a label |
| Input is usually its target | Uses class/target labels |
| Reconstruction loss | Classification loss |
| Compression, denoising, anomaly scoring | Assigning known categories |
| Does not automatically identify fault type | Can identify known fault classes with labelled examples |

---

## 8. Other important neural architectures

### 8.1 Multilayer perceptron

An MLP is a feed-forward network of dense layers. It is useful for tabular features and as a baseline. It does not inherently exploit image locality or sequence order; represent such structure through features or a suitable architecture.

### 8.2 Recurrent neural networks

An RNN processes a sequence while maintaining a hidden state:

\[
h_t=\phi(W_xx_t+W_hh_{t-1}+b_h)
\]
\[
y_t=W_yh_t+b_y
\]

The hidden state carries information from earlier time steps. The same weights are reused at each step. Training commonly uses backpropagation through time (BPTT), which unrolls the recurrence across a sequence. Basic RNNs can struggle with long-range dependencies because of vanishing or exploding gradients.

### 8.3 LSTM and GRU

LSTMs use gates and a cell state to control what is retained, forgotten, and exposed. A simplified LSTM:

\[
f_t=\sigma(W_f[x_t,h_{t-1}]+b_f)
\]
\[
i_t=\sigma(W_i[x_t,h_{t-1}]+b_i)
\]
\[
\tilde C_t=\tanh(W_C[x_t,h_{t-1}]+b_C)
\]
\[
C_t=f_t\odot C_{t-1}+i_t\odot\tilde C_t
\]
\[
o_t=\sigma(W_o[x_t,h_{t-1}]+b_o)
\]
\[
h_t=o_t\odot\tanh(C_t)
\]

The forget gate controls retained memory, input gate controls new information, and output gate controls the exposed hidden state. GRUs use a simpler gated design with fewer gates and no separate cell state.

### 8.4 Attention and Transformers

Scaled dot-product attention:

\[
Attention(Q,K,V)=softmax\left(\frac{QK^T}{\sqrt{d_k}}\right)V
\]

- Query (Q): what a position is looking for.
- Key (K): what each position offers for matching.
- Value (V): information combined using attention weights.
- dk: key dimension; scaling controls dot-product magnitude.

A Transformer combines attention, feed-forward layers, residual connections, normalisation, and positional information. It can process sequence positions in parallel during training, unlike a basic recurrent network. Standard self-attention has computational and memory costs that grow quadratically with sequence length.

### 8.5 Generative model families

- **Autoregressive models / LLMs:** predict the next token conditioned on previous tokens.
- **Variational autoencoders:** learn probabilistic latent representations and generate by sampling.
- **GANs:** a generator creates samples while a discriminator distinguishes generated from real samples.
- **Diffusion models:** learn to reverse a gradual noising process and generate samples from noise.

These families solve different generation problems and are not interchangeable.

---

## 9. Evaluation, diagnosis, and model improvement

Evaluate according to the real cost of mistakes, not only one convenient score.

### 9.1 Confusion matrix

| | Predicted positive | Predicted negative |
|---|---:|---:|
| Actual positive | TP | FN |
| Actual negative | FP | TN |

TP: correct positive; TN: correct negative; FP: false alarm; FN: missed positive.

### 9.2 Classification metrics

\[
Accuracy=\frac{TP+TN}{TP+TN+FP+FN}
\]
\[
Precision=\frac{TP}{TP+FP}
\]
\[
Recall=\frac{TP}{TP+FN}
\]
\[
Specificity=\frac{TN}{TN+FP}
\]
\[
F1=2\frac{Precision\times Recall}{Precision+Recall}
\]

**Worked example:** TP=40, FP=10, FN=5, TN=45; total=100.

- Accuracy=(40+45)/100=85%.
- Precision=40/(40+10)=80%.
- Recall=40/(40+5)=88.89%.
- Specificity=45/(45+10)=81.82%.
- F1=2(0.8×0.8889)/(0.8+0.8889)≈84.21%.

For safety-critical fault detection, missing a real fault may be more costly than a false alarm, so recall may be prioritised. In other applications, false positives may be expensive.

### 9.3 Thresholds and probability scores

A binary model may output probability p. Predict positive if p≥τ. Lowering τ often increases recall but can reduce precision. Select τ on validation data, freeze it, and then evaluate on test data.

### 9.4 ROC and precision-recall curves

- ROC plots true-positive rate against false-positive rate across thresholds.
- ROC-AUC summarises ranking performance.
- Precision-recall curves are often more informative when the positive class is rare.

A high ROC-AUC does not guarantee useful precision at the operating point, especially with severe class imbalance.

### 9.5 Regression metrics

\[
MAE=\frac{1}{N}\sum_i|y_i-\hat y_i|
\]
\[
MSE=\frac{1}{N}\sum_i(y_i-\hat y_i)^2
\]
\[
RMSE=\sqrt{MSE}
\]
\[
R^2=1-\frac{\sum_i(y_i-\hat y_i)^2}{\sum_i(y_i-\bar y)^2}
\]

RMSE is in the target's units and penalises large errors more strongly. R² can be negative on test data if the model performs worse than predicting the test-set mean.

### 9.6 Underfitting and overfitting

- **Underfitting:** model is too simple or insufficiently trained; training and validation performance are both poor.
- **Overfitting:** model learns training-specific noise; training performance is good but validation/test performance is poor.
- **Good generalisation:** training and validation performance are strong and reasonably close.

Reduce overfitting with representative data, valid augmentation, lower model capacity, regularisation, dropout, early stopping, and leakage-safe splits.

### 9.7 Learning curves and diagnosis

Plot training and validation loss against epochs:
- both high: underfitting or optimisation problem;
- training low, validation high: overfitting or distribution mismatch;
- both decrease: learning is progressing;
- validation worsens while training improves: consider early stopping.

Inspect errors by class, machine, operating condition, time period, and sensor. Aggregate metrics can conceal systematic failures.

### 9.8 Calibration and uncertainty

A calibrated model's predictions made with confidence p should be correct about p fraction of the time over suitable groups. A classifier can rank examples well but be poorly calibrated. Platt scaling and isotonic regression are calibration methods fitted using held-out validation data.

A confidence score is not automatically a reliable uncertainty measure. Uncertainty estimates can support human review or abstention.

---

## 10. Deployment, inference, and MLOps

Training creates a model artifact; deployment makes it usable in a real system.

### 10.1 Training versus inference

- **Training:** parameters are updated using an objective.
- **Inference:** fixed parameters produce predictions for new inputs.

\[
\text{Raw input}\rightarrow\text{same preprocessing}
\rightarrow\text{model}\rightarrow\text{post-processing}
\rightarrow\text{decision/response}
\]

Inference preprocessing must match training. If training used a scaler and fixed feature order, production must use those same fitted values and order.

### 10.2 Deployment patterns

- **Batch inference:** process many records periodically.
- **Online API:** receive a request and return a prediction.
- **Streaming inference:** continuously process sensor or event streams.
- **Edge inference:** run on a local device, SBC, embedded accelerator, or controller.
- **On-device inference:** execute directly on a phone or computer.

### 10.3 Model packaging

A reproducible release should include:
- model weights or serialized artifact;
- architecture/model code or compatible runtime;
- preprocessing parameters;
- feature names and ordering;
- label-to-index mapping;
- decision threshold;
- model version and training-data version;
- library/runtime versions;
- evaluation report and known limitations.

Saving only neural-network weights is often insufficient to reproduce predictions.

### 10.4 Latency, throughput, and resources

- **Latency:** time to answer one request.
- **Throughput:** requests or samples processed per unit time.
- **Memory footprint:** RAM/VRAM required.
- **Power/energy:** important for battery-powered and embedded devices.

Optimisation options include smaller architectures, quantisation, pruning, distillation, batching, compilation, and hardware acceleration. Each can trade accuracy, latency, memory, and energy differently; measure on the target hardware.

### 10.5 Monitoring

Monitor input schema and missingness, sensor ranges, prediction distributions, latency, failures, model accuracy when ground truth arrives, subgroup performance, and drift.

**Data drift** means the input distribution changes. **Concept drift** means the relationship between inputs and targets changes. Input drift is a reason to investigate, not automatic proof that the model is failing.

### 10.6 Retraining and versioning

1. Detect meaningful performance or data change.
2. Collect and verify new representative labels.
3. Build a candidate dataset with clear provenance.
4. Retrain and compare with the current model.
5. Evaluate on a valid holdout set.
6. Deploy gradually, for example with shadow or canary deployment.
7. Monitor and roll back if necessary.

Do not automatically retrain on every unusual input; corrupted or adversarial data can make a model worse.

---

## 11. Worked mini-project: motor-condition classification

This example connects ECE measurements to a practical ML pipeline. The model is an advisory detector; it does not replace protective relays, safety interlocks, or engineering inspection.

### 11.1 Problem and data

Goal: classify a motor measurement window as healthy or potential fault using vibration and temperature.

For each window, collect vibration samples, temperature, load/current, speed, and a verified condition label. From vibration samples x₁,…,xN derive RMS, standard deviation, peak-to-peak, crest factor, and selected frequency-band energies. Retain operating context because vibration changes with speed and load.

### 11.2 Leakage-safe split

If multiple windows come from each motor, split by motor or recording session when the goal is generalisation to unseen motors/sessions. Do not randomly split adjacent overlapping windows across train and test.

### 11.3 Baseline model

Start with logistic regression or a small decision tree.

\[
p(y=1|x)=\sigma(w^Tx+b)
\]

Logistic regression minimises binary cross-entropy, optionally with regularisation. Compare recall, precision, confusion matrix, and inference time with more complex models.

### 11.4 Neural-network alternatives

An MLP for engineered features:

\[
\text{features}\rightarrow Dense(32,ReLU)
\rightarrow Dense(16,ReLU)\rightarrow Dense(1,Sigmoid)
\]

A 1-D CNN for fixed-length vibration windows:

\[
\text{signal}\rightarrow Conv1D\rightarrow ReLU\rightarrow Pool
\rightarrow Conv1D\rightarrow GlobalPool\rightarrow Sigmoid
\]

The MLP learns from engineered summary features; the 1-D CNN can learn local patterns directly from the waveform. Compare them using the same leakage-safe split.

### 11.5 Operational decision

Suppose validation suggests threshold 0.35 because missing faults is costly. Freeze this threshold before test evaluation. Report TP, FP, FN, TN, recall, and precision. A flagged sample should trigger an inspection workflow, not an automatic declaration that the motor has failed.

### 11.6 Edge deployment

Measure inference latency on the target device; check RAM and storage; verify sampling rate and window length; handle missing or disconnected sensors; log model version and timestamp; and retain a safe fallback if inference fails.

---

## 12. Formula sheet and problem-solving method

### 12.1 Core formulas

| Topic | Formula |
|---|---|
| Neuron | z=wᵀx+b, a=φ(z) |
| Sigmoid | σ(z)=1/(1+e⁻ᶻ) |
| ReLU | max(0,z) |
| Softmax | pₖ=eᶻᵏ/Σⱼeᶻʲ |
| MSE | (1/N)Σᵢ(yᵢ−ŷᵢ)² |
| Binary cross-entropy | −[y ln p+(1−y)ln(1−p)] |
| Gradient descent | θ ← θ−η∇J |
| Standardisation | (x−μ)/σ |
| Min–max scaling | (x−xmin)/(xmax−xmin) |
| Conv output size | floor((H+2P−K)/S)+1 |
| Conv parameters | KhKwCinCout+Cout |
| Reconstruction MSE | (1/N)Σᵢ(xᵢ−x-hatᵢ)² |
| Precision | TP/(TP+FP) |
| Recall | TP/(TP+FN) |
| F1 | 2PR/(P+R) |
| Attention | softmax(QKᵀ/√dk)V |

### 12.2 Common mistakes

1. Treating accuracy as sufficient for imbalanced data.
2. Scaling or imputing the full dataset before splitting.
3. Randomly splitting time-dependent or grouped data without checking leakage.
4. Confusing parameters with hyperparameters.
5. Assuming more layers always mean a better model.
6. Applying softmax to a multi-label problem.
7. Assuming CAE reconstruction error identifies the exact fault type.
8. Selecting a threshold on the test set.
9. Forgetting preprocessing and label mappings when packaging model weights.
10. Treating a high validation score as proof of real-world reliability.
11. Deploying without monitoring input quality and performance.
12. Treating a prediction as guaranteed fact.

### 12.3 How to solve neural-network numericals by hand

1. Write inputs, weights, biases, and activations.
2. Calculate each neuron's weighted sum z.
3. Apply activation to obtain a.
4. Calculate final prediction.
5. Substitute into the specified loss.
6. Differentiate loss with respect to output.
7. Apply chain rule backward through each layer.
8. Calculate every weight and bias gradient.
9. Apply the specified optimiser update.
10. Recalculate the forward pass to verify the direction of change.

### 12.4 How to solve CNN numericals by hand

1. Write input matrix and kernel.
2. Confirm whether the question uses convolution or cross-correlation.
3. Note stride and padding.
4. Calculate output dimensions first.
5. Slide kernel and compute element-wise multiply-and-sum.
6. Add bias and apply activation if requested.
7. For pooling, partition the feature map and apply max or average.
8. Track channel and filter dimensions at every layer.

### 12.5 How to solve CAE numericals

1. Track encoder output shapes.
2. Identify the latent representation.
3. Track decoder output shapes.
4. Compare reconstructed elements with original elements.
5. Calculate the specified reconstruction loss.
6. Explain how the loss gradient updates encoder and decoder parameters.

---

## Further reading

- [Deep Learning book — Goodfellow, Bengio, and Courville](https://www.deeplearningbook.org/)
- [Stanford CS231n: Convolutional Neural Networks for Visual Recognition](https://cs231n.github.io/)
- [Dive into Deep Learning](https://d2l.ai/)
- [scikit-learn User Guide](https://scikit-learn.org/stable/user_guide.html)
- [PyTorch Tutorials](https://pytorch.org/tutorials/)
- [TensorFlow Tutorials](https://www.tensorflow.org/tutorials)
- [The Illustrated Transformer](https://jalammar.github.io/illustrated-transformer/)

**Final perspective:** connect the mathematics to the data and the real decision. A model is useful not because it has many layers or a low training loss, but because it performs reliably on representative unseen data and behaves responsibly in the system where it is used.
