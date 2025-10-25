import pandas as pd
import numpy as np
import talib as ta
import warnings
warnings.filterwarnings("ignore")
import matplotlib.pyplot as plt


class BXtrendPuppyTherapy:
    def __init__(self, data_15m, ema_periods=[20, 50, 200], rsi_period=14, 
                 macd_fast=12, macd_slow=26, macd_signal=9, volume_ma_period=20):
        # Store original 15-minute data
        self.data_15m = data_15m
        
        self.ema_periods = ema_periods
        self.rsi_period = rsi_period
        self.macd_fast = macd_fast
        self.macd_slow = macd_slow
        self.macd_signal = macd_signal
        self.volume_ma_period = volume_ma_period

    def calculate_ema(self, data, period):
        """Calculate Exponential Moving Average"""
        ema = ta.EMA(data['close'], timeperiod=period)
        return pd.Series(ema, index=data.index)

    def calculate_rsi(self, data):
        """Calculate RSI"""
        rsi = ta.RSI(data['close'], timeperiod=self.rsi_period)
        return pd.Series(rsi, index=data.index)

    def calculate_macd(self, data):
        """Calculate MACD"""
        macd, macd_signal, macd_hist = ta.MACD(data['close'], 
                                               fastperiod=self.macd_fast,
                                               slowperiod=self.macd_slow,
                                               signalperiod=self.macd_signal)
        return (pd.Series(macd, index=data.index), 
                pd.Series(macd_signal, index=data.index),
                pd.Series(macd_hist, index=data.index))

    def calculate_volume_ma(self, data):
        """Calculate Volume Moving Average"""
        volume_ma = ta.SMA(data['volume'], timeperiod=self.volume_ma_period)
        return pd.Series(volume_ma, index=data.index)

    def calculate_bollinger_bands(self, data, period=20, std_dev=2):
        """Calculate Bollinger Bands"""
        bb_upper, bb_middle, bb_lower = ta.BBANDS(data['close'], 
                                                 timeperiod=period,
                                                 nbdevup=std_dev,
                                                 nbdevdn=std_dev,
                                                 matype=0)
        return (pd.Series(bb_upper, index=data.index),
                pd.Series(bb_middle, index=data.index),
                pd.Series(bb_lower, index=data.index))

    def calculate_candle_color(self, data):
        """Calculate candle color (green/red)"""
        # Green candle: close > open
        # Red candle: close < open
        green_candle = data['close'] > data['open']
        red_candle = data['close'] < data['open']
        
        return green_candle, red_candle

    def calculate_trend_alignment(self, data):
        """Calculate trend alignment using multiple EMAs"""
        print('herr11')
        ema_20 = self.calculate_ema(data, self.ema_periods[0])
        ema_50 = self.calculate_ema(data, self.ema_periods[1])
        ema_200 = self.calculate_ema(data, self.ema_periods[2])
        print('herr12')
        # Trend alignment score
        trend_score = pd.Series(0.0, index=data.index)
        print('herr13') 
        for i in range(len(trend_score)):
            # Bullish alignment: EMA20 > EMA50 > EMA200
            if (ema_20.iloc[i] > ema_50.iloc[i] > ema_200.iloc[i]):
                trend_score.iloc[i] = 1.0
            # Bearish alignment: EMA20 < EMA50 < EMA200
            elif (ema_20.iloc[i] < ema_50.iloc[i] < ema_200.iloc[i]):
                trend_score.iloc[i] = -1.0
            # Mixed alignment
            else:
                # Calculate partial score
                score = 0
                if ema_20.iloc[i] > ema_50.iloc[i]: score += 0.5
                if ema_50.iloc[i] > ema_200.iloc[i]: score += 0.5
                trend_score.iloc[i] = score
        print('herr14')
        return trend_score, ema_20, ema_50, ema_200

    def calculate_momentum_signals(self, data):
        """Calculate momentum-based signals"""
        print('herr15')
        rsi = self.calculate_rsi(data)
        print('herr16')
        macd, macd_signal, macd_hist = self.calculate_macd(data)
        print('herr17')
        # RSI momentum
        rsi_momentum = rsi.diff(3)
        print('herr18')
        # MACD momentum
        macd_momentum = macd.diff(3)
        macd_hist_momentum = macd_hist.diff(3)
        print('herr19')
        # Momentum score
        momentum_score = pd.Series(0.0, index=data.index)
        print('herr20')
        for i in range(3, len(momentum_score)):
            score = 0
            print('herr21')
            # RSI momentum
            if rsi_momentum.iloc[i] > 0: score += 0.33
            elif rsi_momentum.iloc[i] < 0: score -= 0.33
            print('herr22')
            # MACD momentum
            if macd_momentum.iloc[i] > 0: score += 0.33
            elif macd_momentum.iloc[i] < 0: score -= 0.33
            print('herr23')
            # MACD histogram momentum
            if macd_hist_momentum.iloc[i] > 0: score += 0.34
            elif macd_hist_momentum.iloc[i] < 0: score -= 0.34
            print('herr24')
            momentum_score.iloc[i] = score
        
        return momentum_score, rsi, macd, macd_signal, macd_hist

    def calculate_volume_confirmation(self, data):
        """Calculate volume confirmation signals"""
        volume_ma = self.calculate_volume_ma(data)
        
        # Volume confirmation
        volume_confirmation = pd.Series(0.0, index=data.index)
        
        for i in range(self.volume_ma_period, len(volume_confirmation)):
            if data['volume'].iloc[i] > volume_ma.iloc[i] * 1.2:  # 20% above average
                volume_confirmation.iloc[i] = 1.0
            elif data['volume'].iloc[i] < volume_ma.iloc[i] * 0.8:  # 20% below average
                volume_confirmation.iloc[i] = -1.0
            else:
                volume_confirmation.iloc[i] = 0.0
        
        return volume_confirmation, volume_ma

    def calculate_puppy_therapy_signals(self):
        print('herr5')
        """Calculate BXtrend Puppy Therapy signals"""
        # Calculate all components
        trend_score, ema_20, ema_50, ema_200 = self.calculate_trend_alignment(self.data_15m)
        print('herr6')
        momentum_score, rsi, macd, macd_signal, macd_hist = self.calculate_momentum_signals(self.data_15m)
        print('herr7')
        volume_conf, volume_ma = self.calculate_volume_confirmation(self.data_15m)
        print('herr8')
        green_candle, red_candle = self.calculate_candle_color(self.data_15m)
        bb_upper, bb_middle, bb_lower = self.calculate_bollinger_bands(self.data_15m)
        print('herr9')
        # Initialize signals
        buy_signals = pd.Series(False, index=self.data_15m.index)
        sell_signals = pd.Series(False, index=self.data_15m.index)
        print('herr10')
        # Generate buy signals (green signals required)
        for i in range(len(buy_signals)):
            # Must have green candle
            if green_candle.iloc[i]:
                # Check trend alignment
                if trend_score.iloc[i] > 0:
                    # Check momentum
                    if momentum_score.iloc[i] > 0.3:
                        # Check volume confirmation
                        if volume_conf.iloc[i] >= 0:
                            # Check if price is not overbought (above upper Bollinger Band)
                            if self.data_15m['close'].iloc[i] <= bb_upper.iloc[i]:
                                buy_signals.iloc[i] = True
        print('herr6')
        # Generate sell signals (red signals required)
        for i in range(len(sell_signals)):
            # Must have red candle
            if red_candle.iloc[i]:
                # Check trend alignment
                if trend_score.iloc[i] < 0:
                    # Check momentum
                    if momentum_score.iloc[i] < -0.3:
                        # Check volume confirmation
                        if volume_conf.iloc[i] <= 0:
                            # Check if price is not oversold (below lower Bollinger Band)
                            if self.data_15m['close'].iloc[i] >= bb_lower.iloc[i]:
                                sell_signals.iloc[i] = True
        print('herr7')
        # Convert to numeric signals
        signals = pd.Series(0, index=self.data_15m.index)
        signals[buy_signals] = 1
        signals[sell_signals] = -1
        print('herr8')
        return {
            'signals': signals,
            'buy_signals': buy_signals,
            'sell_signals': sell_signals,
            'trend_score': trend_score,
            'momentum_score': momentum_score,
            'volume_confirmation': volume_conf,
            'green_candles': green_candle,
            'red_candles': red_candle,
            'ema_20': ema_20,
            'ema_50': ema_50,
            'ema_200': ema_200,
            'rsi': rsi,
            'macd': macd,
            'macd_signal': macd_signal,
            'macd_hist': macd_hist,
            'volume_ma': volume_ma,
            'bb_upper': bb_upper,
            'bb_middle': bb_middle,
            'bb_lower': bb_lower
        }

    def validate_ut_signals(self, ut_signals):
        """Validate UT signals using BXtrend Puppy Therapy confirmation"""
        puppy_signals = self.calculate_puppy_therapy_signals()
        print('herr9')
        # Initialize validated signals
        validated_signals = pd.Series(0, index=ut_signals.index)
        print('herr10')
        for i in range(len(validated_signals)):
            if ut_signals.iloc[i] == 1:  # UT buy signal
                # Check if Puppy Therapy confirms buy (green signal)
                if puppy_signals['buy_signals'].iloc[i]:
                    validated_signals.iloc[i] = 1
            elif ut_signals.iloc[i] == -1:  # UT sell signal
                # Check if Puppy Therapy confirms sell (red signal)
                if puppy_signals['sell_signals'].iloc[i]:
                    validated_signals.iloc[i] = -1
        
        return validated_signals

    def get_signal_strength(self):
        """Calculate signal strength based on multiple confirmations"""
        puppy_signals = self.calculate_puppy_therapy_signals()
        
        # Calculate composite strength
        strength = pd.Series(0.0, index=self.data_15m.index)
        
        for i in range(len(strength)):
            if puppy_signals['signals'].iloc[i] == 1:  # Buy signal
                # Combine all positive factors
                score = 0
                if puppy_signals['trend_score'].iloc[i] > 0: score += 0.25
                if puppy_signals['momentum_score'].iloc[i] > 0: score += 0.25
                if puppy_signals['volume_confirmation'].iloc[i] > 0: score += 0.25
                if puppy_signals['green_candles'].iloc[i]: score += 0.25
                strength.iloc[i] = score
                
            elif puppy_signals['signals'].iloc[i] == -1:  # Sell signal
                # Combine all negative factors
                score = 0
                if puppy_signals['trend_score'].iloc[i] < 0: score -= 0.25
                if puppy_signals['momentum_score'].iloc[i] < 0: score -= 0.25
                if puppy_signals['volume_confirmation'].iloc[i] < 0: score -= 0.25
                if puppy_signals['red_candles'].iloc[i]: score -= 0.25
                strength.iloc[i] = score
        
        return strength
