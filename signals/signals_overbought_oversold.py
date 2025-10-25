import pandas as pd
import numpy as np
import talib as ta
import warnings
warnings.filterwarnings("ignore")
import matplotlib.pyplot as plt


class OverboughtOversoldIndicator:
    def __init__(self, data_15m, rsi_period=[14, 14], stoch_period=[14, 14], 
                 rsi_overbought=70, rsi_oversold=30, stoch_overbought=80, stoch_oversold=20):
        # Store original 15-minute data
        self.data_15m = data_15m
        
        # Resample to 30-minute timeframe
        self.data_30m = self._resample_data(data_15m, '30T')
        
        self.rsi_period = rsi_period
        self.stoch_period = stoch_period
        self.rsi_overbought = rsi_overbought
        self.rsi_oversold = rsi_oversold
        self.stoch_overbought = stoch_overbought
        self.stoch_oversold = stoch_oversold

    def _resample_data(self, data, timeframe):
        """Resample OHLC data to a higher timeframe"""
        resampled = data.resample(timeframe, closed='left', label='left').agg({
            'open': 'first',
            'high': 'max',
            'low': 'min',
            'close': 'last',
            'volume': 'sum'
        })
        return resampled.dropna()

    def calculate_rsi(self, data, period):
        """Calculate RSI for a given timeframe"""
        rsi = ta.RSI(data['close'], timeperiod=period)
        return pd.Series(rsi, index=data.index)

    def calculate_stochastic(self, data, period):
        """Calculate Stochastic Oscillator for a given timeframe"""
        stoch_k, stoch_d = ta.STOCH(data['high'], data['low'], data['close'],
                                   fastk_period=period,
                                   slowk_period=3,
                                   slowd_period=3)
        return pd.Series(stoch_k, index=data.index), pd.Series(stoch_d, index=data.index)

    def calculate_williams_r(self, data, period):
        """Calculate Williams %R for a given timeframe"""
        williams_r = ta.WILLR(data['high'], data['low'], data['close'], timeperiod=period)
        return pd.Series(williams_r, index=data.index)

    def calculate_cci(self, data, period):
        """Calculate Commodity Channel Index for a given timeframe"""
        cci = ta.CCI(data['high'], data['low'], data['close'], timeperiod=period)
        return pd.Series(cci, index=data.index)

    def calculate_overbought_oversold_signals(self, data, timeframe_idx):
        """Calculate overbought/oversold signals for a given timeframe"""
        # Calculate indicators
        rsi = self.calculate_rsi(data, self.rsi_period[timeframe_idx])
        stoch_k, stoch_d = self.calculate_stochastic(data, self.stoch_period[timeframe_idx])
        williams_r = self.calculate_williams_r(data, self.stoch_period[timeframe_idx])
        cci = self.calculate_cci(data, self.stoch_period[timeframe_idx])
        
        # Initialize signals
        signals = pd.Series(0, index=data.index)
        
        # RSI signals
        rsi_overbought = rsi > self.rsi_overbought
        rsi_oversold = rsi < self.rsi_oversold
        
        # Stochastic signals
        stoch_overbought = (stoch_k > self.stoch_overbought) & (stoch_d > self.stoch_overbought)
        stoch_oversold = (stoch_k < self.stoch_oversold) & (stoch_d < self.stoch_oversold)
        
        # Williams %R signals
        williams_overbought = williams_r > -20
        williams_oversold = williams_r < -80
        
        # CCI signals
        cci_overbought = cci > 100
        cci_oversold = cci < -100
        
        # Combined overbought signal (at least 2 indicators agree)
        overbought_count = (rsi_overbought.astype(int) + 
                           stoch_overbought.astype(int) + 
                           williams_overbought.astype(int) + 
                           cci_overbought.astype(int))
        
        # Combined oversold signal (at least 2 indicators agree)
        oversold_count = (rsi_oversold.astype(int) + 
                         stoch_oversold.astype(int) + 
                         williams_oversold.astype(int) + 
                         cci_oversold.astype(int))
        
        # Generate signals
        signals[overbought_count >= 2] = -1  # Sell signal (overbought)
        signals[oversold_count >= 2] = 1     # Buy signal (oversold)
        
        return signals, {
            'rsi': rsi,
            'stoch_k': stoch_k,
            'stoch_d': stoch_d,
            'williams_r': williams_r,
            'cci': cci,
            'overbought_count': overbought_count,
            'oversold_count': oversold_count
        }

    def calculate_trend_strength(self, data, timeframe_idx):
        """Calculate trend strength based on indicator divergence and momentum"""
        # Calculate indicators
        rsi = self.calculate_rsi(data, self.rsi_period[timeframe_idx])
        stoch_k, stoch_d = self.calculate_stochastic(data, self.stoch_period[timeframe_idx])
        
        # Calculate price momentum
        price_momentum = data['close'].pct_change(5)
        
        # Calculate RSI momentum
        rsi_momentum = rsi.diff(5)
        
        # Calculate Stochastic momentum
        stoch_momentum = stoch_k.diff(5)
        
        # Trend strength calculation
        trend_strength = pd.Series(0.0, index=data.index)
        
        for i in range(5, len(data)):
            # Positive momentum alignment
            if (price_momentum.iloc[i] > 0 and 
                rsi_momentum.iloc[i] > 0 and 
                stoch_momentum.iloc[i] > 0):
                trend_strength.iloc[i] = 1.0  # Strong uptrend
            # Negative momentum alignment
            elif (price_momentum.iloc[i] < 0 and 
                  rsi_momentum.iloc[i] < 0 and 
                  stoch_momentum.iloc[i] < 0):
                trend_strength.iloc[i] = -1.0  # Strong downtrend
            # Mixed momentum
            else:
                # Calculate partial strength based on alignment
                alignment_score = 0
                if price_momentum.iloc[i] > 0: alignment_score += 0.33
                if rsi_momentum.iloc[i] > 0: alignment_score += 0.33
                if stoch_momentum.iloc[i] > 0: alignment_score += 0.33
                
                if price_momentum.iloc[i] < 0: alignment_score -= 0.33
                if rsi_momentum.iloc[i] < 0: alignment_score -= 0.33
                if stoch_momentum.iloc[i] < 0: alignment_score -= 0.33
                
                trend_strength.iloc[i] = alignment_score
        
        return trend_strength

    def calculate_all_signals(self):
        """Calculate overbought/oversold signals for all timeframes"""
        # Calculate signals for each timeframe
        signals_15m, indicators_15m = self.calculate_overbought_oversold_signals(self.data_15m, 0)
        signals_30m, indicators_30m = self.calculate_overbought_oversold_signals(self.data_30m, 1)
        
        # Calculate trend strength
        trend_strength_15m = self.calculate_trend_strength(self.data_15m, 0)
        trend_strength_30m = self.calculate_trend_strength(self.data_30m, 1)
        
        # Forward fill 30-minute signals to 15-minute timeframe
        signals_30m_resampled = signals_30m.reindex(self.data_15m.index).fillna(method='ffill')
        trend_strength_30m_resampled = trend_strength_30m.reindex(self.data_15m.index).fillna(method='ffill')
        
        # Combine signals with trend strength validation
        combined_signals = pd.Series(0, index=self.data_15m.index)
        
        for i in range(len(combined_signals)):
            # Both timeframes must agree for a strong signal
            if signals_15m.iloc[i] == signals_30m_resampled.iloc[i] and signals_15m.iloc[i] != 0:
                # Check trend strength alignment
                if (signals_15m.iloc[i] == 1 and 
                    trend_strength_15m.iloc[i] > 0 and 
                    trend_strength_30m_resampled.iloc[i] > 0):
                    combined_signals.iloc[i] = 1  # Strong buy
                elif (signals_15m.iloc[i] == -1 and 
                      trend_strength_15m.iloc[i] < 0 and 
                      trend_strength_30m_resampled.iloc[i] < 0):
                    combined_signals.iloc[i] = -1  # Strong sell
                else:
                    combined_signals.iloc[i] = 0  # Weak signal
            else:
                combined_signals.iloc[i] = 0
        
        return {
            '15m': signals_15m,
            '30m': signals_30m_resampled,
            'combined': combined_signals,
            'trend_strength_15m': trend_strength_15m,
            'trend_strength_30m': trend_strength_30m_resampled,
            'indicators_15m': indicators_15m,
            'indicators_30m': indicators_30m
        }

    def validate_ut_signals(self, ut_signals):
        """Validate UT signals using overbought/oversold confirmation"""
        ooi_signals = self.calculate_all_signals()
        
        # Initialize validated signals
        validated_signals = pd.Series(0, index=ut_signals.index)
        
        for i in range(len(validated_signals)):
            if ut_signals.iloc[i] == 1:  # UT buy signal
                # Check if not overbought and trend strength is positive
                if (ooi_signals['combined'].iloc[i] != -1 and 
                    ooi_signals['trend_strength_15m'].iloc[i] > 0):
                    validated_signals.iloc[i] = 1
            elif ut_signals.iloc[i] == -1:  # UT sell signal
                # Check if not oversold and trend strength is negative
                if (ooi_signals['combined'].iloc[i] != 1 and 
                    ooi_signals['trend_strength_15m'].iloc[i] < 0):
                    validated_signals.iloc[i] = -1
        
        return validated_signals
