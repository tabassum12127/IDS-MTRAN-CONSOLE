# IDS-MTran on IDS-Synth: results

Every number below is read from a JSON file in this folder. IDS-Synth is a simulated office network with 41% attacks, so these scores must never be compared with the 99% published on NSL-KDD.

## Sanity check

A random forest on our preprocessing reproduces the data card: binary accuracy 0.951 (card 0.947), five-class accuracy 0.939 (card 0.943), macro F1 0.883 (card 0.887). Within one point: yes.

## full41: test split (23,141 records)

Shipped bundle full41-1.0.0 (seed 1, the median of seeds [0, 1, 2, 3, 4] by validation macro F1).

| Metric | Shipped seed, 95% campaign interval | Mean over 5 seeds (sd) |
|---|---|---|
| Accuracy | 0.917 (0.884 to 0.945) | 0.941 (0.015) |
| Macro F1 | 0.849 (0.783 to 0.884) | 0.880 (0.018) |
| False alarms at 95% detection | 0.053 (0.019 to 0.097) | 0.026 (0.015) |
| Recall, known attacks | 0.954 (0.924 to 0.972) | 0.956 (0.013) |
| Recall, unseen attacks | 0.762 (0.583 to 0.906) | 0.880 (0.062) |

Recall per class: normal 0.987, dos 0.895, probe 0.953, r2l 0.615, u2r 0.593.
Seed range of macro F1: 0.849 to 0.906.

Calibration: temperature scaling lowers the test expected calibration error from 0.053 to 0.032 (mean over seeds).

| Method | Accuracy | Macro F1 | False alarms at 95% detection | Recall, unseen |
|---|---|---|---|---|
| IDS-MTran full41 | 0.941 | 0.880 | 0.026 | 0.880 |
| Random forest | 0.939 | 0.883 | 0.011 | 0.825 |
| Gradient boosting | 0.932 | 0.878 | 0.017 | 0.847 |
| Multilayer perceptron | 0.920 | 0.856 | 0.041 | 0.838 |

Mean macro F1 0.880: IDS-MTran loses to the strongest baseline, Random forest (0.883). Baselines are mean of 3 seeds, IDS-MTran mean of 5.

Novelty (threshold flags 5% of known validation records):

| Score | Unseen flagged | Known test flagged | By unseen type |
|---|---|---|---|
| max softmax | 0.172 | 0.055 | fin_xmas_scan 0.04, http_form_bruteforce 0.45, http_tunnel 0.77, ntp_amplification 0.01 |
| energy | 0.168 | 0.059 | fin_xmas_scan 0.04, http_form_bruteforce 0.44, http_tunnel 0.71, ntp_amplification 0.01 |

The console uses max-softmax. The choice was fixed before the test split was read: it needs no extra calibration and its threshold has a plain meaning (1 minus the top probability). Energy is reported alongside for comparison only.

## lite28: test split (23,141 records)

Shipped bundle lite28-1.0.0 (seed 3, the median of seeds [0, 1, 2, 3, 4] by validation macro F1).

| Metric | Shipped seed, 95% campaign interval | Mean over 5 seeds (sd) |
|---|---|---|
| Accuracy | 0.865 (0.824 to 0.902) | 0.880 (0.008) |
| Macro F1 | 0.711 (0.662 to 0.751) | 0.738 (0.016) |
| False alarms at 95% detection | 0.240 (0.115 to 0.383) | 0.221 (0.043) |
| Recall, known attacks | 0.876 (0.785 to 0.926) | 0.878 (0.014) |
| Recall, unseen attacks | 0.709 (0.511 to 0.870) | 0.725 (0.013) |

Recall per class: normal 0.982, dos 0.905, probe 0.800, r2l 0.362, u2r 0.276.
Seed range of macro F1: 0.711 to 0.757.

Calibration: temperature scaling raises the test expected calibration error from 0.030 to 0.079 (mean over seeds). The temperature is fitted on validation, so a rise means validation and test disagree.

| Method | Accuracy | Macro F1 | False alarms at 95% detection | Recall, unseen |
|---|---|---|---|---|
| IDS-MTran lite28 | 0.880 | 0.738 | 0.221 | 0.725 |
| Random forest | 0.897 | 0.750 | 0.132 | 0.698 |
| Gradient boosting | 0.883 | 0.739 | 0.224 | 0.689 |
| Multilayer perceptron | 0.884 | 0.737 | 0.362 | 0.689 |

Mean macro F1 0.738: IDS-MTran loses to the strongest baseline, Random forest (0.750). Baselines are mean of 3 seeds, IDS-MTran mean of 5.

Novelty (threshold flags 5% of known validation records):

| Score | Unseen flagged | Known test flagged | By unseen type |
|---|---|---|---|
| max softmax | 0.055 | 0.050 | fin_xmas_scan 0.10, http_form_bruteforce 0.07, http_tunnel 0.10, ntp_amplification 0.00 |
| energy | 0.052 | 0.056 | fin_xmas_scan 0.09, http_form_bruteforce 0.08, http_tunnel 0.10, ntp_amplification 0.00 |

The console uses max-softmax. The choice was fixed before the test split was read: it needs no extra calibration and its threshold has a plain meaning (1 minus the top probability). Energy is reported alongside for comparison only.

## Search

full41: 24 random configurations, one seed each, on a fixed 25% class-stratified sample of the training split (17550 rows), at most 10 epochs with patience 3. The top 3 were rerun with seeds [0, 1, 2] and ranked by mean validation macro F1, then mean r2l and u2r recall, then calibration error after temperature scaling. Test never read.

Chosen: learning rate 0.0024, weight decay 5.1e-06, dropout 0.3, width 32, heads 2, focal gamma 0.0, class weights none, batch 128, label smoothing 0.1.

lite28: 24 random configurations, one seed each, on a fixed 25% class-stratified sample of the training split (17550 rows), at most 10 epochs with patience 3. The top 3 were rerun with seeds [0, 1, 2] and ranked by mean validation macro F1, then mean r2l and u2r recall, then calibration error after temperature scaling. Test never read.

Chosen: learning rate 0.0024, weight decay 5.1e-06, dropout 0.3, width 32, heads 2, focal gamma 0.0, class weights none, batch 128, label smoothing 0.1.

Both feature sets draw the same 24 configurations (random seed 2026) and both chose trial 1, so the chosen settings are the same.

## Ablations (full41, 3 seeds each)

Each row changes one thing in the chosen configuration and trains on the search budget (25% sample).

| Variant | Parameters | Validation macro F1 (sd) | Test macro F1 | Test r2l recall | Test u2r recall |
|---|---|---|---|---|---|
| full model | 108,133 | 0.934 (0.002) | 0.869 | 0.785 | 0.544 |
| no cfe | 95,461 | 0.940 (0.003) | 0.871 | 0.863 | 0.475 |
| no pwp | 107,173 | 0.934 (0.008) | 0.862 | 0.815 | 0.512 |
| fine only | 28,613 | 0.902 (0.014) | 0.855 | 0.865 | 0.577 |
| mid only | 28,869 | 0.929 (0.006) | 0.866 | 0.764 | 0.523 |
| macro only | 38,117 | 0.938 (0.000) | 0.871 | 0.822 | 0.503 |
| cnn only | 31,909 | 0.927 (0.004) | 0.861 | 0.824 | 0.478 |
| with focal | 108,133 | 0.930 (0.008) | 0.859 | 0.752 | 0.500 |

Parts whose removal does not lower the score are not earning their cost on this data; the table says so plainly.

## Simulator check

Simulator check: the Range shares its behaviour definitions with the IDS-Synth training data, so these detection rates are upper bounds and never real-world accuracy.

## Performance

tools/bench.py with lite28-1.0.0: p95 event-to-store latency 0.12 s at 50 events a second, peak memory 384 MB.

## Limits

- IDS-Synth is simulated. A model that does well here has learned our design of a network, not a real one.
- Attacks are 41% of rows against well under 1% on real networks; false alarm rates would matter far more in practice.
- Payload content is not modelled, so web exploits and u2r sessions are only partly visible, and the header-only lite28 model cannot see content features at all.
- The search and the ablations used a 25% training sample to fit the compute budget; the final seeds used the whole training split.
