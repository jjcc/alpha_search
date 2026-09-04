"""AlphaSearch02 dependence-aware uncertainty, DSR, and CSCV/PBO."""
from __future__ import annotations
import argparse, itertools, json, math
from pathlib import Path
import numpy as np
import polars as pl
from scipy.stats import kurtosis, norm, rankdata, skew

def hac_mean(x: np.ndarray, lag: int = 4) -> dict:
    x=x[np.isfinite(x)]; n=len(x); mu=float(x.mean()); centered=x-mu
    long_var=float(np.dot(centered,centered)/n)
    for k in range(1,min(lag,n-1)+1):
        gamma=float(np.dot(centered[k:],centered[:-k])/n)
        long_var += 2*(1-k/(lag+1))*gamma
    se=math.sqrt(max(long_var,0)/n)
    return {"n":n,"mean":mu,"hac_lag":lag,"hac_se":se,"ci95_lower":mu-1.96*se,"ci95_upper":mu+1.96*se}

def dsr(x: np.ndarray, tournament_sharpes: np.ndarray, trials: int = 800, horizon: int = 5) -> dict:
    x=x[np.isfinite(x)]; daily_sr=float(x.mean()/x.std(ddof=1)); effective_n=max(2,len(x)//horizon)
    gamma=0.5772156649015329
    sr_sigma=float(np.nanstd(tournament_sharpes,ddof=1))
    expected_max=sr_sigma*((1-gamma)*norm.ppf(1-1/trials)+gamma*norm.ppf(1-1/(trials*math.e)))
    s=float(skew(x,bias=False)); k=float(kurtosis(x,fisher=False,bias=False))
    denom=math.sqrt(max(1-s*daily_sr+((k-1)/4)*daily_sr*daily_sr,1e-12))
    probability=float(norm.cdf((daily_sr-expected_max)*math.sqrt(effective_n-1)/denom))
    return {"daily_sharpe":daily_sr,"annualized_5d_sharpe":daily_sr*math.sqrt(252/horizon),"effective_n":effective_n,"skew":s,"pearson_kurtosis":k,"excess_kurtosis":k-3.0,"expected_max_daily_sharpe":expected_max,"dsr_probability":probability}

def cscv_pbo(matrix: np.ndarray, blocks: int = 8) -> dict:
    indices=np.array_split(np.arange(matrix.shape[0]),blocks); percentiles=[]; selected=[]
    for train_blocks in itertools.combinations(range(blocks),blocks//2):
        train=np.concatenate([indices[i] for i in train_blocks]); test=np.concatenate([indices[i] for i in range(blocks) if i not in train_blocks])
        train_scores=np.nanmean(matrix[train],axis=0); winner=int(np.nanargmax(train_scores)); test_scores=np.nanmean(matrix[test],axis=0)
        percentile=float(rankdata(test_scores,method="average")[winner]/len(test_scores)); percentiles.append(percentile); selected.append(winner)
    return {"splits":len(percentiles),"pbo":float(np.mean(np.array(percentiles)<=.5)),"median_oos_percentile":float(np.median(percentiles)),"distinct_is_winners":len(set(selected))}

def run(root: Path) -> dict:
    source=root/'artifacts/alphasearch02/full_tournament_daily.parquet'; manifest=json.loads((root/'artifacts/alphasearch02/diversity_manifest.json').read_text())
    frame=pl.read_parquet(source); pivot=frame.pivot(on='formula_hash',index='trade_date',values='spread',aggregate_function='first').sort('trade_date')
    hashes=pivot.columns[1:]; matrix=pivot.select(hashes).to_numpy(); sharpes=np.nanmean(matrix,axis=0)/np.nanstd(matrix,axis=0,ddof=1)
    reps=[]
    for item in manifest['retained']:
        h=item['formula_hash']; x=pivot[h].to_numpy(); reps.append({"formula_hash":h,"direction":item['direction'],"hac":hac_mean(x),"dsr":dsr(x,sharpes)})
    result={"population":{"attempted_trials":800,"finite_completed_formulas":len(hashes),"dates":matrix.shape[0]},"full_tournament_cscv":cscv_pbo(matrix),"representatives":reps,"note":"DSR uses five-session effective sample size because daily forward spreads overlap; it is signal-defense evidence, not a portfolio Sharpe."}
    path=root/'artifacts/alphasearch02/statistical_defense.json'; path.write_text(json.dumps(result,indent=2,sort_keys=True)); return result
if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('--root',default='.'); a=p.parse_args(); print(json.dumps(run(Path(a.root)),indent=2,sort_keys=True))
