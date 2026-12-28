"""Offline, per-meal-type forecasts. Inputs contain no student identifiers."""
from dataclasses import dataclass
from datetime import datetime
from math import sqrt, isfinite, floor
from statistics import mean
import numpy as np
import config

METHODS=("Bookings","Simple average","Weighted average","No-show forecast","Ridge regression")
WINDOWS=(7,14,30)


@dataclass(frozen=True)
class Observation:
    day: str
    cutoff: datetime
    ready: datetime
    bookings: int
    actual: int

    def __post_init__(self):
        if (type(self.bookings)!=int or type(self.actual)!=int or
            not 0<=self.actual<=self.bookings or self.ready<self.cutoff):
            raise ValueError("Invalid finalized observation.")


def validate(rows):
    if any(a.day>=b.day or a.cutoff>=b.cutoff for a,b in zip(rows,rows[1:])):
        raise ValueError("Use distinct records in chronological order.")


def average(rows,weights=None):
    validate(rows)
    weights=[1]*len(rows) if weights is None else weights
    if not rows or len(weights)!=len(rows) or any(not isfinite(w) or w<=0 for w in weights):
        raise ValueError("Use one positive weight per observation.")
    return sum(r.actual*w for r,w in zip(rows,weights))/sum(weights)


def weights(n):
    if config.RECENCY_STEP<=0:
        raise ValueError("Recency step must be positive.")
    return [1+i*config.RECENCY_STEP for i in range(n)]


def no_show(rows):
    n=sum(r.bookings for r in rows)
    return sum(r.bookings-r.actual for r in rows)/n if n else None


def people(value):
    if not isfinite(value):
        raise ValueError("Invalid forecast.")
    return max(0,floor(value+.5))


def features(day,bookings,past):
    weekday=datetime.fromisoformat(day).weekday()
    if type(bookings)!=int or bookings<0 or not past:
        raise ValueError("Invalid model inputs.")
    return [bookings,past[-1].actual,average(past),no_show(past) or 0,
            *(int(weekday==i) for i in range(7))]


def ridge(x,y,target):
    """Standardize on training rows alone, with an unpenalized intercept."""
    x=np.asarray(x,dtype=float)
    y=np.asarray(y,dtype=float)
    if not all(np.isfinite(v).all() for v in (x,y,target)) or config.RIDGE_PENALTY<=0:
        raise ValueError("Check regression features and penalty.")
    mu=x.mean(axis=0)
    scale=x.std(axis=0)
    scale[scale<1e-9]=1
    z=(x-mu)/scale
    coef=np.linalg.solve(z.T@z+config.RIDGE_PENALTY*np.eye(z.shape[1]),z.T@(y-y.mean()))
    return float(y.mean()+((target-mu)/scale)@coef)


def metrics(errors):
    if not errors:
        return None
    return dict(n=len(errors),mae=mean(map(abs,errors)),rmse=sqrt(mean(x*x for x in errors)),
                bias=mean(errors),under=100*sum(x<0 for x in errors)/len(errors))


def available(rows,cutoff,n):
    out=[]
    for row in reversed(rows):
        if row.ready<cutoff:
            out.append(row)
            if len(out)==n:
                break
    return out[::-1]


def design(rows,n):
    """Build each training example from the information at its own deadline."""
    examples=[]
    prior=[]
    for r in rows:
        past=available(prior,r.cutoff,n)
        if len(past)==n:
            examples.append((r,features(r.day,r.bookings,past)))
        prior.append(r)
    return examples


def forecasts(rows,examples,day,cutoff,bookings,n):
    if n not in WINDOWS or type(bookings)!=int or bookings<0:
        raise ValueError("Check window and bookings.")
    past=available(rows,cutoff,n)
    result={METHODS[0]:bookings}
    train=[(r,x) for r,x in examples if r.ready<cutoff and r.day<day]
    if len(past)==n:
        result[METHODS[1]]=people(average(past))
        result[METHODS[2]]=people(average(past,weights(n)))
        rate=no_show(past)
        if rate is not None:
            # Round the exact attendance fraction half up, even at a binary float tie.
            total=sum(r.bookings for r in past)
            numerator=bookings*sum(r.actual for r in past)
            result[METHODS[3]]=(2*numerator+total)//(2*total)
        if len(train)>=config.RIDGE_MINIMUM:
            value=ridge([x for _,x in train],[r.actual for r,_ in train],features(day,bookings,past))
            result[METHODS[4]]=min(bookings,people(value))
    return result,past,len(train)


def evaluate(rows,n):
    validate(rows)
    examples=design(rows,n)
    trials=[]
    for r,_ in examples[-60:]:
        guesses,_,_=forecasts(rows,examples,r.day,r.cutoff,r.bookings,n)
        trials.append((r,guesses))
    # Compare models only on common cutoffs. Require five holdout meals.
    full=[t for t in trials if len(t[1])==len(METHODS)]
    trials=(full if len(full)>=5 else trials)[-30:]
    scores={}
    if len(trials)>=5:
        for name in METHODS:
            if all(name in g for _,g in trials):
                scores[name]=metrics([g[name]-r.actual for r,g in trials])
    return examples,trials,scores

