## ----setup, include=FALSE-----------------------------------------------------
knitr::opts_chunk$set(echo = TRUE, message = FALSE, warning = TRUE,
                      fig.width = 8, fig.height = 5, out.width = "100%")
options(width = 95)
options(pillar.width = 110)


## ----jaccard-by-hand----------------------------------------------------------
a <- c(1, 1, 0, 0)
b <- c(1, 0, 1, 0)
sum(a == 1 & b == 1) / sum(a == 1 | b == 1)


## ----install, eval=FALSE------------------------------------------------------
# install.packages(c("applicable", "insuranceData", "dplyr", "ggplot2",
#                    "rpart", "distill", "rmarkdown"))


## ----packages-----------------------------------------------------------------
library(applicable)
library(dplyr)
library(ggplot2)
library(rpart)


## ----data-checks--------------------------------------------------------------
data("AutoClaims", package = "insuranceData")
raw <- tibble::as_tibble(AutoClaims)
stopifnot(all(c("STATE", "CLASS", "AGE", "PAID") %in% names(raw)))
print(summary(raw))
print(colSums(is.na(raw)))

claims <- raw |>
  transmute(claim_id = row_number(),  # row tracker, never a predictor
            PAID, AGE,
            STATE = trimws(as.character(STATE)),
            CLASS = trimws(as.character(CLASS)))

# Fail visibly rather than silently dropping or imputing records.
stopifnot(!anyNA(claims),
          all(is.finite(claims$PAID)), all(claims$PAID >= 0),
          all(is.finite(claims$AGE)), all(claims$AGE >= 0 & claims$AGE <= 110),
          all(nzchar(claims$STATE)), all(nzchar(claims$CLASS)))

# Fixed teaching bands, chosen before splitting or inspecting outcomes.
claims <- claims |>
  mutate(AGE_BAND = as.character(cut(
    AGE, breaks = c(-Inf, 25, 45, 65, Inf), right = FALSE,
    labels = c("under_25", "25_to_44", "45_to_64", "65_plus")
  )))
claims |> count(AGE_BAND) |> knitr::kable()


## ----split--------------------------------------------------------------------
set.seed(20261204)
idx <- sample.int(nrow(claims))
n_train <- floor(0.60 * length(idx))
n_valid <- floor(0.20 * length(idx))
train <- claims[idx[seq_len(n_train)], ]
valid <- claims[idx[n_train + seq_len(n_valid)], ]
test  <- claims[idx[(n_train + n_valid + 1):length(idx)], ]
tibble(split = c("training", "validation", "test"),
       n = c(nrow(train), nrow(valid), nrow(test)))


## ----encoder------------------------------------------------------------------
feature_vars <- c("STATE", "CLASS", "AGE_BAND")
vocabulary <- lapply(train[feature_vars], function(x) sort(unique(x)))

encode_claims <- function(dat, vocabulary) {
  supported <- rep(TRUE, nrow(dat))
  pieces <- lapply(names(vocabulary), function(v) {
    values <- as.character(dat[[v]])
    supported <<- supported & !is.na(values) & values %in% vocabulary[[v]]
    block <- outer(values, vocabulary[[v]], `==`) * 1L
    block[is.na(block)] <- 0L
    colnames(block) <- paste(v, vocabulary[[v]], sep = "__")
    block
  })
  x <- do.call(cbind, pieces)
  colnames(x) <- make.names(colnames(x), unique = TRUE)
  list(x = x, supported = supported)
}

tr <- encode_claims(train, vocabulary)
va <- encode_claims(valid, vocabulary)
te <- encode_claims(test, vocabulary)
stopifnot(all(tr$supported), all(tr$x %in% c(0, 1)),
          all(rowSums(tr$x) == length(feature_vars)),
          all(colSums(tr$x) > 0),
          identical(colnames(tr$x), colnames(va$x)),
          identical(colnames(tr$x), colnames(te$x)))

tibble(feature = colnames(tr$x), prevalence = colMeans(tr$x)) |>
  arrange(prevalence) |>
  head(12)


## ----fit-domain---------------------------------------------------------------
set.seed(20261205)
domain_mean <- apd_similarity(tr$x, quantile = NA_real_, method = "jaccard")
domain_mean
autoplot(domain_mean)


## ----scoring-helper-----------------------------------------------------------
score_encoded <- function(object, encoded) {
  ans <- tibble(similarity = rep(NA_real_, nrow(encoded$x)),
                similarity_pctl = rep(NA_real_, nrow(encoded$x)))
  ok <- which(encoded$supported)
  if (length(ok)) {
    ans[ok, ] <- applicable::score(
      object, new_data = encoded$x[ok, , drop = FALSE], add_percentile = TRUE
    )
    stopifnot(all(is.finite(as.matrix(ans[ok, ]))),
              all(ans$similarity[ok] >= 0 & ans$similarity[ok] <= 1),
              all(ans$similarity_pctl[ok] >= 0 & ans$similarity_pctl[ok] <= 100))
  }
  ans
}
valid_scores <- score_encoded(domain_mean, va)
bind_cols(valid |> select(claim_id, STATE, CLASS, AGE_BAND), valid_scores) |>
  arrange(similarity_pctl) |>
  head(10)


## ----verify-score-------------------------------------------------------------
i <- which(va$supported)[1]
stopifnot(!is.na(i))
new_x <- va$x[i, ]
shared <- as.vector(tr$x %*% new_x)
union <- rowSums(tr$x) + sum(new_x) - shared
manual_mean <- mean(shared / union)
stopifnot(isTRUE(all.equal(manual_mean, valid_scores$similarity[i],
                          tolerance = 1e-8)))
tibble(manual_mean, package_mean = valid_scores$similarity[i])

set.seed(20261205)
domain_q90 <- apd_similarity(tr$x, quantile = 0.90, method = "jaccard")
valid_q90 <- score_encoded(domain_q90, va)
tibble(mean_similarity = valid_scores$similarity,
       q90_similarity = valid_q90$similarity) |>
  summarise(across(everything(), list(min = ~min(.x, na.rm = TRUE),
                                     max = ~max(.x, na.rm = TRUE))),
            distinct_q90 = n_distinct(q90_similarity, na.rm = TRUE)) |>
  knitr::kable(digits = 3)


## ----severity-model-----------------------------------------------------------
model_data <- data.frame(PAID = train$PAID, tr$x, check.names = FALSE)
severity_fit <- rpart(
  PAID ~ ., data = model_data, method = "anova",
  control = rpart.control(cp = 0.01, minbucket = 40, maxdepth = 4, xval = 0)
)
terminal_nodes <- sum(severity_fit$frame$var == "<leaf>")
tibble(terminal_nodes) |> knitr::kable()

predict_supported <- function(encoded) {
  out <- rep(NA_real_, nrow(encoded$x))
  ok <- which(encoded$supported)
  if (length(ok)) out[ok] <- predict(
    severity_fit, newdata = as.data.frame(encoded$x[ok, , drop = FALSE])
  )
  out
}

make_results <- function(dat, encoded, scores) {
  bind_cols(dat |> select(claim_id, PAID, STATE, CLASS, AGE_BAND), scores) |>
    mutate(supported = encoded$supported,
           prediction = predict_supported(encoded),
           baseline = mean(train$PAID))
}
valid_results <- make_results(valid, va, valid_scores)


## ----validation-rule----------------------------------------------------------
add_review <- function(results, cutoff) {
  results |>
    mutate(review_reason = case_when(
      !supported ~ "Unknown category / missing input",
      similarity_pctl < cutoff ~ "Low similarity",
      TRUE ~ "No domain flag"
    ))
}

error_table <- function(results) {
  results |>
    group_by(review_reason) |>
    summarise(n = n(), predicted_n = sum(is.finite(prediction)),
              mean_paid = mean(PAID),
              mae = if (any(is.finite(prediction)))
                mean(abs(PAID - prediction), na.rm = TRUE) else NA_real_,
              rmse = if (any(is.finite(prediction)))
                sqrt(mean((PAID - prediction)^2, na.rm = TRUE)) else NA_real_,
              .groups = "drop") |>
    mutate(share = n / sum(n))
}

# Sensitivity analysis uses validation only.
validation_sensitivity <- bind_rows(lapply(c(1, 5, 10), function(cutoff) {
  error_table(add_review(valid_results, cutoff)) |>
    mutate(cutoff_percentile = cutoff, .before = 1)
}))
knitr::kable(validation_sensitivity, digits = 2)
cutoff <- 5  # Retained for illustration; freeze before examining test results.


## ----test-assessment----------------------------------------------------------
test_scores <- score_encoded(domain_mean, te)
test_results <- make_results(test, te, test_scores) |>
  add_review(cutoff)
knitr::kable(error_table(test_results), digits = 2)

# Compare models on exactly the same supported test rows.
comparison <- test_results |>
  filter(supported) |>
  summarise(n = n(),
            tree_mae = mean(abs(PAID - prediction)),
            baseline_mae = mean(abs(PAID - baseline)),
            tree_rmse = sqrt(mean((PAID - prediction)^2)),
            baseline_rmse = sqrt(mean((PAID - baseline)^2)))
knitr::kable(comparison, digits = 2)

test_results |>
  summarise(total_claims = n(),
            prediction_coverage = mean(supported),
            no_flag_share = mean(review_reason == "No domain flag"),
            review_share = mean(review_reason != "No domain flag"))


## ----errors-by-similarity-----------------------------------------------------
ggplot(filter(test_results, supported),
       aes(similarity_pctl, abs(PAID - prediction))) +
  geom_point(alpha = 0.25) +
  geom_vline(xintercept = cutoff, linetype = "dashed") +
  scale_y_continuous(trans = "log1p") +
  labs(x = "Training-reference similarity percentile (0–100)",
       y = "Absolute payment error, USD (log1p scale)",
       title = "Does unfamiliarity coincide with larger errors?") +
  theme_minimal()


## ----subgroup-check-----------------------------------------------------------
test_results |>
  group_by(AGE_BAND) |>
  summarise(n = n(), review_rate = mean(review_reason != "No domain flag"),
            mae = if (any(supported))
              mean(abs(PAID - prediction), na.rm = TRUE) else NA_real_,
            .groups = "drop") |>
  knitr::kable(digits = 2)


## ----stress-tests-------------------------------------------------------------
probe <- train[rep(1, 3), ]
probe$STATE[2] <- "UNSEEN_STATE"
probe$AGE[3] <- 120  # Deliberately implausible; keep its existing encoded band.
probe_encoded <- encode_claims(probe, vocabulary)
probe_scores <- score_encoded(domain_mean, probe_encoded)
tibble(scenario = c("Recorded training profile", "Unseen state",
                    "Age changed without updating encoded band"),
       supported = probe_encoded$supported,
       raw_age_valid = is.finite(probe$AGE) & probe$AGE >= 0 & probe$AGE <= 110) |>
  bind_cols(probe_scores)

stopifnot(!probe_encoded$supported[2],
          is.na(probe_scores$similarity[2]),
          isTRUE(all.equal(probe_scores$similarity[1],
                           probe_scores$similarity[3])))


## ----session-info-------------------------------------------------------------
sessionInfo()

