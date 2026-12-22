---
title: "From straight lines to smooth curves: understanding GAMs in R"
description: |
  How generalized additive models learn curved relationships, when they are useful, and how to build them with gam and tidymodels.
author:
  - name: Jasper Lok
    url: https://jasperlok.netlify.app/
date: 2026-12-01
output:
  distill::distill_article:
    toc: true
    toc_depth: 4
    self_contained: false
bibliography: ["ref.bib"]
biblio-style: "apa"
link-citations: true
categories:
  - Machine Learning
  - Supervised Learning
---



# Why let a regression line bend?

A **generalized additive model (GAM)** is a regression model that can learn curved relationships between predictors and an outcome.

Imagine predicting a flower's sepal length from its other measurements and its species. A straight-line model assumes that each extra centimetre of petal length has the same effect on the prediction. A GAM lets that relationship bend: the effect can be stronger in one part of the range and weaker in another.

Our question in this post is:

> Can we capture curved relationships while keeping predictions understandable as a sum of individual contributions?

We will work through three questions:

1. How does a GAM turn smooth curves into a prediction?
2. What are its strengths, limitations, and practical considerations?
3. How do we fit it using `gam` directly and through tidymodels?

The examples use a continuous outcome, with both numeric measurements and a categorical predictor.

# How does a GAM work?

## Step 1: Describe the contributions

A basic GAM has this form:

$$g(E[Y \mid X]) = \beta_0 + f_1(X_1) + f_2(X_2) + \cdots + \beta Z.$$

Here:

- **The outcome** is the quantity we want to predict, such as sepal length.
- **The intercept**, or baseline, is the model's starting point.
- **Smooth functions**, such as $f_1$, describe potentially curved relationships with numeric predictors.
- **Ordinary regression terms**, such as $\beta Z$, can represent straight-line effects or differences between categories.
- **The link function**, $g$, connects the expected outcome to the sum of these contributions. For ordinary continuous-outcome regression, it can simply leave the expected value unchanged.

“Additive” means that the contributions are added together **on the link scale**. It does not mean that every relationship is a straight line. For a binary outcome, for example, a logistic GAM adds contributions on the log-odds scale, then converts the result to a probability.

## Step 2: Fit smooth curves

Smooth curves are often built from splines: mathematical building blocks that combine into a flexible curve. Too much flexibility can follow random noise. Too little can miss a real pattern. Smoothing controls balance these two problems.

The two R implementations below fit those curves differently. The `gam` package uses **backfitting**: it repeatedly updates each contribution while accounting for the others. The `mgcv` package uses penalized smooths and can estimate their smoothness during fitting. See the [gam documentation](https://cran.r-project.org/web/packages/gam/refman/gam.html) [@GAMManual] and [mgcv documentation](https://stat.ethz.ch/R-manual/R-devel/library/mgcv/html/gam.html) [@MGCVManual].

## Step 3: Add the contributions

Consider a deliberately hypothetical prediction for a flower:

- The intercept contributes **5.0 cm**.
- The petal-length smooth contributes **0.7 cm**.
- The sepal-width smooth contributes **0.2 cm**.
- The species adjustment contributes **0.3 cm**.

With an identity link, the predicted sepal length is **5.0 + 0.7 + 0.2 + 0.3 = 6.2 cm**. These values illustrate the calculation; they are not estimates from the models below.

A smooth contribution is evaluated at the flower's measurement. Unlike a straight-line term, it need not change by the same amount for every extra centimetre.

# When is a GAM useful?

A GAM is worth considering when relationships are likely to be smooth but not straight, and understanding individual contributions matters. Its value depends on whether that flexibility improves predictions on new data.

| Strength | Practical limitation |
|:--|:--|
| Learns curved relationships without choosing a specific polynomial shape in advance. | Too much flexibility can fit noise; too little can miss a real pattern. |
| Shows each predictor's fitted contribution in a plot. | Related predictors can make individual contributions difficult to separate. |
| Combines numeric smooths with categorical and linear terms. | Interactions need to be specified when one predictor's relationship depends on another. |
| Supports continuous, binary, and count outcomes through suitable families and links. | Distributional assumptions still need checking. |
| Offers more flexibility than a straight-line model. | The extra complexity may bring little improvement, and extrapolation remains uncertain. |

Compare a GAM with a linear model using the same predictors. If their validation errors are similar, the simpler model may be sufficient.

# Considerations before fitting the model

## Match the outcome to the family

 Gaussian regression is a starting point for continuous measurements with roughly constant residual spread. Binary outcomes often use binomial regression with a logit link. Counts may use Poisson regression with a log link; excess variation may call for another family, such as negative binomial.

## Choose the model structure

 Not every numeric predictor needs smoothing. Keep a straight-line term when it adequately describes the relationship. Category codes should remain factors unless a numeric interpretation is justified.

## Validate the whole learning process

 Use cross-validation within training data to compare choices such as `df` or model structure. Keep a final test set untouched until decisions are made. Do not keep modifying the model to improve the same test score.

 Repeated observations from the same person, location, or time series may need group-aware or time-based splits and a model that accounts for dependence.

## Check support and stability

 Sparse regions give less reliable curves. In `iris`, species and measurements are related, so some combinations have little support. Avoid interpreting curves as evidence for combinations rarely observed.

Related predictors can explain the same patterns. This is called **concurvity**, a nonlinear counterpart of collinearity. Predictions may remain useful even when individual effects are unstable. See the [mgcv documentation](https://stat.ethz.ch/R-manual/R-devel/library/mgcv/html/concurvity.html) [@GAMConcurvity].

## Handle missing values and categorical predictors

 Fit imputation or other learned preprocessing only on training data. Decide how to handle new factor levels before deployment; a model cannot estimate a new category's effect from no examples.

## Consider interactions and interpretation

 If the petal-length relationship differs by species, the shared-curve model may be inadequate. `mgcv` supports factor-specific smooths and multidimensional smooths, but these need enough data and validation.

 A smooth describes an association conditional on the included variables. It does not show that changing one measurement would cause another to change.


# Demonstration

## Which R packages will we use?

We will use two interfaces:

- **`gam`:** fit smoothing splines directly, with flexibility specified through degrees of freedom.
- **tidymodels with `mgcv`:** organize fitting and prediction in a workflow, with smoothing penalties estimated by the engine.

These packages use different fitting methods. The examples illustrate two ways to build a GAM rather than reproduce an identical fit.

Our workflow will be:

1. Prepare the data and create a shared train-test split.
2. Fit a model using `gam` directly.
3. Build a GAM workflow with tidymodels and inspect its diagnostics.
4. Compare prediction errors with a linear-regression baseline.

## Import and check the data

We will use R's built-in `iris` dataset. It contains measurements of 150 flowers from three species; measurements are in centimetres. No data download is needed. See the [iris dataset documentation](https://stat.ethz.ch/R-manual/R-devel/library/datasets/html/iris.html) [@GAMIrisData].

| Variable       | Type               | Role                        |
|----------------|--------------------|-----------------------------|
| `Sepal.Length` | Numeric            | Outcome                     |
| `Petal.Length` | Numeric            | Smooth predictor            |
| `Sepal.Width`  | Numeric            | Smooth predictor            |
| `Species`      | Categorical factor | Species-specific adjustment |

The model uses a shared pair of smooth curves across species, plus a different baseline adjustment for each species. It does **not** fit a separate curve for every species. Species must be known when making a prediction.

Run the following chunks in order in a fresh R session. The two examples share the same training and test data. R 4.1 or later is needed for the `|>` pipe.

## Setup

Install the packages once if needed:


``` r
install.packages(c("gam", "mgcv", "tidymodels"))
# To render this document to HTML:
install.packages(c("distill", "rmarkdown", "knitr"))
```

## Train-test split

Keep 80% of the flowers for training and 20% for testing, with each species represented in both sets. The test set stays out of model fitting.


``` r
flowers <- datasets::iris[
  , c("Sepal.Length", "Petal.Length", "Sepal.Width", "Species")
]
stopifnot(!anyNA(flowers), is.factor(flowers$Species))

set.seed(2026)
train_id <- unlist(lapply(
  split(seq_len(nrow(flowers)), flowers$Species),
  function(i) sample(i, size = floor(0.8 * length(i)))
), use.names = FALSE)

train <- flowers[train_id, ]
test <- flowers[-train_id, ]

table(train$Species) # 40 flowers per species
```

```
## 
##     setosa versicolor  virginica 
##         40         40         40
```

``` r
table(test$Species)  # 10 flowers per species
```

```
## 
##     setosa versicolor  virginica 
##         10         10         10
```

``` r
score <- function(truth, prediction) {
  data.frame(
    RMSE = sqrt(mean((truth - prediction)^2)),
    MAE = mean(abs(truth - prediction))
  )
}
```

## Method 1: Use the `gam` package directly

### Specify and fit the model

Here we use the package literally named `gam`. Its `s()` function adds a smoothing spline; `df = 4` requests approximately four degrees of freedom, controlling the curve's flexibility. Larger values allow more complex curves. See the [gam package reference](https://cran.r-project.org/web/packages/gam/refman/gam.html) [@GAMManual].


``` r
library(gam)

# Explicitly select this package's smoother: mgcv also has an s().
s <- gam::s

fit_direct <- gam::gam(
  Sepal.Length ~ s(Petal.Length, df = 4) +
    s(Sepal.Width, df = 4) + Species,
  data = train,
  family = gaussian(link = "identity")
)

summary(fit_direct)
```

```
## 
## Call: gam::gam(formula = Sepal.Length ~ s(Petal.Length, df = 4) + s(Sepal.Width, 
##     df = 4) + Species, family = gaussian(link = "identity"), 
##     data = train)
## Deviance Residuals:
##        Min         1Q     Median         3Q        Max 
## -0.8131090 -0.1921016 -0.0003462  0.1815491  0.6864987 
## 
## (Dispersion Parameter for gaussian family taken to be 0.0926)
## 
##     Null Deviance: 78.3759 on 119 degrees of freedom
## Residual Deviance: 10.0914 on 108.9998 degrees of freedom
## AIC: 67.4487 
## 
## Number of Local Scoring Iterations: NA 
## 
## Anova for Parametric Effects
##                          Df Sum Sq Mean Sq  F value    Pr(>F)    
## s(Petal.Length, df = 4)   1 62.204  62.204 671.8814 < 2.2e-16 ***
## s(Sepal.Width, df = 4)    1  3.402   3.402  36.7475 1.968e-08 ***
## Species                   2  1.443   0.722   7.7931 0.0006865 ***
## Residuals               109 10.091   0.093                       
## ---
## Signif. codes:  0 '***' 0.001 '**' 0.01 '*' 0.05 '.' 0.1 ' ' 1
## 
## Anova for Nonparametric Effects
##                         Npar Df Npar F  Pr(F)
## (Intercept)                                  
## s(Petal.Length, df = 4)       3 1.5331 0.2100
## s(Sepal.Width, df = 4)        3 1.8956 0.1346
## Species
```

``` r
plot(fit_direct, se = TRUE)
```

<div class="figure">
<img src="figure/direct-gam-1.png" alt="plot of chunk direct-gam" width="100%" />
<p class="caption">plot of chunk direct-gam</p>
</div><div class="figure">
<img src="figure/direct-gam-2.png" alt="plot of chunk direct-gam" width="100%" />
<p class="caption">plot of chunk direct-gam</p>
</div><div class="figure">
<img src="figure/direct-gam-3.png" alt="plot of chunk direct-gam" width="100%" />
<p class="caption">plot of chunk direct-gam</p>
</div>

`Species` enters as an ordinary factor term. R represents its categories using contrasts, so we do not need to replace the species names with arbitrary numbers. With the default contrasts, `setosa` is the reference category.

The smooth plots show **contributions to the prediction**, not complete predicted sepal lengths. Read them alongside the other terms; an upward curve indicates a larger fitted contribution in that part of the predictor's range.

### Make predictions


``` r
pred_direct <- predict(fit_direct, newdata = test, type = "response")
score(test$Sepal.Length, pred_direct)
```

```
##        RMSE       MAE
## 1 0.3202501 0.2711811
```

``` r
head(data.frame(
  actual = test$Sepal.Length,
  predicted = as.numeric(pred_direct)
))
```

```
##   actual predicted
## 1    5.1  5.004122
## 2    5.4  5.383728
## 3    4.6  4.942943
## 4    5.4  5.170405
## 5    5.4  5.030778
## 6    5.1  5.170405
```

RMSE and MAE measure prediction error in centimetres; smaller values are better. RMSE penalizes large mistakes more strongly than MAE. A single small test set gives only a rough estimate of future performance.

## Method 2: Use tidymodels

### Specify the model and workflow

Tidymodels provides a common framework for model specifications, preprocessing, fitting, and evaluation. Its GAM engine here is **mgcv**, so this is a second implementation, not a wrapper around the first example's `gam` package.

For a workflow, put the smooth terms in `add_model(..., formula = ...)` and use a plain predictor formula for preprocessing. This follows the [tidymodels GAM engine documentation](https://parsnip.tidymodels.org/reference/details_gen_additive_mod_mgcv.html) [@GAMEngine].


``` r
library(tidymodels)

# Switch to the smoother used by the mgcv engine.
s <- mgcv::s

gam_spec <- gen_additive_mod() |>
  set_mode("regression") |>
  set_engine("mgcv", method = "REML", family = gaussian())

gam_workflow <- workflow() |>
  add_formula(
    Sepal.Length ~ Petal.Length + Sepal.Width + Species,
    blueprint = hardhat::default_formula_blueprint(indicators = "none")
  ) |>
  add_model(
    gam_spec,
    formula = Sepal.Length ~ s(Petal.Length, k = 6) +
      s(Sepal.Width, k = 6) + Species
  )

fit_tidy <- fit(gam_workflow, data = train)

tidy_predictions <- predict(fit_tidy, new_data = test) |>
  bind_cols(test)

metric_set(rmse, mae)(
  tidy_predictions,
  truth = Sepal.Length,
  estimate = .pred
)
```

```
## # A tibble: 2 × 3
##   .metric .estimator .estimate
##   <chr>   <chr>          <dbl>
## 1 rmse    standard       0.317
## 2 mae     standard       0.268
```

The blueprint preserves `Species` as a factor for the engine's model formula; the model handles its contrasts internally. No manual dummy-variable recipe is needed here.

In `mgcv`, **`k = 6` is a basis-size setting, not a request for six degrees of freedom**. It sets an upper limit on the complexity available to each smooth. `method = "REML"` estimates the smoothing penalties from the training data. A fitted curve can therefore be much simpler than the limit allows. These controls are different from `gam`'s `df = 4`, so the examples need not produce identical predictions. See [mgcv's basis-dimension guidance](https://stat.ethz.ch/R-manual/R-devel/library/mgcv/html/choose.k.html) [@GAMBasis].

### Inspect the smooths and diagnostics

Extract the fitted engine to inspect the smooths and diagnostics:


``` r
engine_fit <- extract_fit_engine(fit_tidy)
summary(engine_fit)
```

```
## 
## Family: gaussian 
## Link function: identity 
## 
## Formula:
## Sepal.Length ~ s(Petal.Length, k = 6) + s(Sepal.Width, k = 6) + 
##     Species
## 
## Parametric coefficients:
##                   Estimate Std. Error t value Pr(>|t|)    
## (Intercept)         6.2165     0.2830  21.963   <2e-16 ***
## Speciesversicolor  -0.3316     0.4036  -0.822    0.413    
## Speciesvirginica   -0.7253     0.4480  -1.619    0.108    
## ---
## Signif. codes:  0 '***' 0.001 '**' 0.01 '*' 0.05 '.' 0.1 ' ' 1
## 
## Approximate significance of smooth terms:
##                   edf Ref.df     F p-value    
## s(Petal.Length) 2.082  2.669 28.54 < 2e-16 ***
## s(Sepal.Width)  2.012  2.511 12.19 4.4e-06 ***
## ---
## Signif. codes:  0 '***' 0.001 '**' 0.01 '*' 0.05 '.' 0.1 ' ' 1
## 
## R-sq.(adj) =   0.86   Deviance explained = 86.7%
## -REML = 36.061  Scale est. = 0.092105  n = 120
```

``` r
plot(engine_fit, pages = 1, shade = TRUE)
```

<div class="figure">
<img src="figure/diagnostics-1.png" alt="plot of chunk diagnostics" width="100%" />
<p class="caption">plot of chunk diagnostics</p>
</div>

``` r
set.seed(2026)
mgcv::gam.check(engine_fit)
```

<div class="figure">
<img src="figure/diagnostics-2.png" alt="plot of chunk diagnostics" width="100%" />
<p class="caption">plot of chunk diagnostics</p>
</div>

```
## 
## Method: REML   Optimizer: outer newton
## full convergence after 4 iterations.
## Gradient range [-6.78966e-09,4.154908e-10]
## (score 36.06067 & scale 0.09210518).
## Hessian positive definite, eigenvalue range [0.2823311,57.5096].
## Model rank =  13 / 13 
## 
## Basis dimension (k) checking results. Low p-value (k-index<1) may
## indicate that k is too low, especially if edf is close to k'.
## 
##                   k'  edf k-index p-value
## s(Petal.Length) 5.00 2.08    1.14    0.92
## s(Sepal.Width)  5.00 2.01    1.18    0.95
```

``` r
mgcv::concurvity(engine_fit, full = TRUE)
```

```
##               para s(Petal.Length) s(Sepal.Width)
## worst    0.9983629       0.9966709      0.5326283
## observed 0.9983629       0.9443052      0.4509503
## estimate 0.9983629       0.9459451      0.4076907
```

In the summary, **effective degrees of freedom (EDF)** near 1 indicate an approximately straight-line smooth; larger values allow more curvature. The shaded bands show uncertainty about smooth effects, not prediction intervals for individual flowers.

Check residual plots for remaining patterns and changes in spread. A low `k-index` with a small diagnostic p-value can suggest that `k` is too small, particularly when EDF approaches its upper limit. Investigate and refit on training data; do not treat one diagnostic p-value as a pass/fail rule. See the [gam.check documentation](https://stat.ethz.ch/R-manual/R-devel/library/mgcv/html/gam.check.html) [@GAMDiagnostics].

## Compare the models on the test set

A GAM is useful only if its flexibility serves the task. Compare both models with linear regression using the same predictors and split:


``` r
fit_linear <- lm(
  Sepal.Length ~ Petal.Length + Sepal.Width + Species,
  data = train
)
pred_linear <- predict(fit_linear, newdata = test)

comparison <- rbind(
  data.frame(model = "Linear regression",
             score(test$Sepal.Length, pred_linear)),
  data.frame(model = "gam package",
             score(test$Sepal.Length, pred_direct)),
  data.frame(model = "tidymodels + mgcv",
             score(test$Sepal.Length, tidy_predictions$.pred))
)
comparison
```

```
##               model      RMSE       MAE
## 1 Linear regression 0.3219026 0.2712032
## 2       gam package 0.3202501 0.2711811
## 3 tidymodels + mgcv 0.3172939 0.2679604
```

Read the computed table rather than assuming a GAM wins. If errors are similar, the simpler model may be enough. The examples intentionally use different smoothing approaches, so this is a demonstration, not a controlled comparison of package quality.

In the verified run, test RMSE was about **0.322 cm for linear regression**, **0.320 cm for `gam`**, and **0.317 cm for tidymodels with `mgcv`**. These small differences do not establish a meaningful advantage on just 30 test flowers. The concurvity diagnostics also show substantial overlap between petal length and the other model terms, reinforcing the need for caution when interpreting individual effects.

## Record the software environment

The chunks above generate the model summaries, plots, and comparison table when run. Record package versions alongside your results:



# Conclusion

A GAM replaces selected straight-line terms with smooth curves while retaining an additive prediction equation. This makes it useful when relationships bend and we still want to inspect each predictor's contribution.

Before relying on a fitted model, ask:

- **Does the flexibility help?** Compare held-out errors with a simpler model.
- **Are the curves supported by the data?** Inspect sparse regions, diagnostics, and concurvity.
- **Does the model match the application?** Check the outcome family, interactions, and validation design.

Both demonstrations have been executed. In this small example, their test errors were close to linear regression, so the results offer little evidence for preferring the more flexible models. Treat the dataset as a teaching example.

Thanks for reading the post until the end.

Feel free to contact me through [email](mailto:jasper.jh.lok@gmail.com) or [LinkedIn](https://www.linkedin.com/in/jasper-l-13426232/) if you have any suggestions on future topics to share.

Refer to this link for the [blog disclaimer](https://jasperlok.netlify.app/blog_disclaimer.html).

Till next time, happy learning!


