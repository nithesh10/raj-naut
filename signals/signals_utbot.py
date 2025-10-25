import pandas as pd
import numpy as np
import talib as ta
import warnings
warnings.filterwarnings("ignore")
import matplotlib.pyplot as plt


class UTBotAlerts:
    def __init__(self, data_1h, key_value=[1,1], atr_period=[10,10], use_heikin_ashi=True):
        # Store original 1-hour data
        self.data_1h = data_1h
        
        # Resample to 4H timeframe
        self.data_4h = self._resample_data(data_1h, '4h')
        
        
        self.key_value = key_value
        self.atr_period = atr_period
        self.use_heikin_ashi = use_heikin_ashi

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

    def calculate_atr(self, data, period):
        high = data['high']
        low = data['low']
        close = data['close']
        atr = ta.ATR(high, low, close, timeperiod=period)
        return atr
    
    
    def calculate_stoch_rsi(self, data, period):
        """Calculate Stochastic RSI"""
        rsi = ta.RSI(data['close'], timeperiod=period)
        stoch_rsi_k = ta.STOCH(rsi, rsi, rsi,
                              fastk_period=period,
                              slowk_period=3,
                              slowd_period=3)[0]
        stoch_rsi_d = ta.STOCH(rsi, rsi, rsi,
                              fastk_period=period,
                              slowk_period=3,
                              slowd_period=3)[1]
        return pd.Series(stoch_rsi_k, index=data.index), pd.Series(stoch_rsi_d, index=data.index)

    def calculate_heikin_ashi(self, data):
        ha_close = (data['open'] + data['high'] + data['low'] + data['close']) / 4
        return ha_close

    def calculate_signals_for_timeframe(self, data, key_value, atr_period,ff = False):
        # Calculate ATR and nLoss based on Key Value
        atr = self.calculate_atr(data, atr_period)
        n_loss = key_value * atr
        # stoch_rsi_k, stoch_rsi_d = self.calculate_stoch_rsi(data, 14)
        # Heikin Ashi or regular close prices
        if self.use_heikin_ashi:
            src = self.calculate_heikin_ashi(data)
        else:
            src = data['close']

        # Initialize ATR Trailing Stop and Position arrays
        atr_trailing_stop = np.zeros(len(src))
        pos = np.zeros(len(src))

        for i in range(1, len(src)):
            prev_atr_trailing_stop = atr_trailing_stop[i-1]
            
            if src[i] > prev_atr_trailing_stop and src[i-1] > prev_atr_trailing_stop:
                atr_trailing_stop[i] = max(prev_atr_trailing_stop, src[i] - n_loss[i])
            elif src[i] < prev_atr_trailing_stop and src[i-1] < prev_atr_trailing_stop:
                atr_trailing_stop[i] = min(prev_atr_trailing_stop, src[i] + n_loss[i])
            elif src[i] > prev_atr_trailing_stop:
                atr_trailing_stop[i] = src[i] - n_loss[i]
            else:
                atr_trailing_stop[i] = src[i] + n_loss[i]

            if src[i-1] < prev_atr_trailing_stop and src[i] > prev_atr_trailing_stop:
                pos[i] = 1
            elif src[i-1] > prev_atr_trailing_stop and src[i] < prev_atr_trailing_stop:
                pos[i] = -1
            else:
                pos[i] = pos[i-1]

        # Calculate EMA
        ema = ta.EMA(src, timeperiod=atr_period)

        # Generate Buy and Sell signals based on crossovers
        above = (ema > atr_trailing_stop) & (np.roll(ema, 1) <= np.roll(atr_trailing_stop, 1))
        below = (ema < atr_trailing_stop) & (np.roll(ema, 1) >= np.roll(atr_trailing_stop, 1))
        buy = (src > atr_trailing_stop) & above
        sell = (src < atr_trailing_stop) & below

        # stoch = np.where(stoch_rsi_k > stoch_rsi_d, 1, np.where(stoch_rsi_k < stoch_rsi_d, -1, 0))

        # Output the signals as a Series
        signals = np.zeros(len(src))
        
        signals = np.where(buy, 1, signals)
        signals = np.where(sell, -1, signals)
        # # Forward fill 1 until it's -1 and -1 until it's 1
        if ff:
            for i in range(1, len(signals)):
                if signals[i-1] == 1 and signals[i] != -1:
                    signals[i] = 1 
                elif signals[i-1] == -1 and signals[i] != 1:
                    signals[i] = -1
        
        return pd.Series(signals, index=data.index)#, pd.Series(stoch, index=data.index)

    def calculate_all_signals(self):
        # Calculate signals for 1h and 4h timeframes
        signals_1h = self.calculate_signals_for_timeframe(self.data_1h, self.key_value[0], self.atr_period[0],ff = True)
        signals_4h = self.calculate_signals_for_timeframe(self.data_4h, self.key_value[1], self.atr_period[1],ff = True)
        


        # Forward fill 4h signals to 1-hour timeframe
        signals_4h = signals_4h.shift(1)
        signals_4h_resampled = signals_4h.reindex(self.data_1h.index).fillna(method='ffill')
        # stoch_4h = stoch_4h.reindex(self.data_1h.index).fillna(method='ffill')

        # stoch = np.where((stoch_1h == 1) | (stoch_4h == 1), 1, np.where((stoch_1h == -1) | (stoch_4h == -1), -1, 0))

        return {
            '1h': signals_1h,
            '4h': signals_4h_resampled,
        }