from core_10x.exec_control import CONVERT_VALUES_ON

from xxfin.ccy import Ccy
from xxfin.dev_data_helpers.data_creator import DataCreator
from xxfin.ir_rate_mkt_conventions import COMPOUNDING, DAY_COUNT_CONVENTION, FIXING_CONVENTION, TENOR_FREQUENCY, IRRateMktConventions
from xxfin.mkt_conventions import BIZDAY_ROLL_RULE, FinCalendar, RDate

data = (
    dict(
        mkt_name                = 'SOFR',
        ccy                     = 'USD',
        calendar                = 'US|',

        settle_offset           = RDate('2B'),
        roll_rule_to_settle     = BIZDAY_ROLL_RULE.FOLLOWING,
        settlement_calendar     = 'FD|',
        spot_offset             = RDate('2B'),
        fixing_offset           = RDate('-1B'),
        roll_rule_for_fixing    = BIZDAY_ROLL_RULE.FOLLOWING,
        roll_rule               = BIZDAY_ROLL_RULE.MOD_FOLLOWING,

        dc_convention           = DAY_COUNT_CONVENTION.ACT360,
        compounding             = COMPOUNDING.SIMPLE,

        fixing_frequency        = RDate('1B'),

        #-- floating leg
        tenor_frequency         = TENOR_FREQUENCY.YEAR,
        fixing_convention       = FIXING_CONVENTION.IN_ARREARS,

        #-- fixed leg
        fixed_leg_swap_dc_convention    = DAY_COUNT_CONVENTION.ACT360,
        fixed_leg_swap_compounding      = COMPOUNDING.SIMPLE,
        fixed_leg_swap_tenor_frequency  = TENOR_FREQUENCY.YEAR
    ),
    dict(
        mkt_name                = 'SONIA',
        ccy                     = 'GBP',
        calendar                = 'GB|',

        settle_offset           = RDate('0B'),      ## GBP SONIA OIS: no payment lag and a T+0 start (Strata's GBP-FIXED-1Y-SONIA-OIS)
        roll_rule_to_settle     = BIZDAY_ROLL_RULE.FOLLOWING,
        settlement_calendar     = 'GB|',
        spot_offset             = RDate('0B'),
        fixing_offset           = RDate( '-1B'),
        roll_rule_for_fixing    = BIZDAY_ROLL_RULE.FOLLOWING,
        roll_rule               = BIZDAY_ROLL_RULE.MOD_FOLLOWING,

        dc_convention           = DAY_COUNT_CONVENTION.ACT365,
        compounding             = COMPOUNDING.SIMPLE,

        fixing_frequency        = RDate('1B'),

        #-- floating leg
        tenor_frequency         = TENOR_FREQUENCY.YEAR,
        fixing_convention       = FIXING_CONVENTION.IN_ARREARS,

        #-- fixed leg
        fixed_leg_swap_dc_convention    = DAY_COUNT_CONVENTION.ACT365,
        fixed_leg_swap_compounding      = COMPOUNDING.SIMPLE,
        fixed_leg_swap_tenor_frequency  = TENOR_FREQUENCY.YEAR
    ),

    ## TONA: as Strata's JPY-FIXED-1Y-TONAR-OIS (ACT/365F, 2-day payment and spot lags)
    dict(
        mkt_name            = 'TONA',
        ccy                 = 'JPY',
        calendar            = 'JP|',

        settle_offset           = RDate('2B'),
        roll_rule_to_settle     = BIZDAY_ROLL_RULE.FOLLOWING,
        settlement_calendar     = 'JP|',
        spot_offset             = RDate('2B'),
        fixing_offset           = RDate('-1B'),
        roll_rule_for_fixing    = BIZDAY_ROLL_RULE.FOLLOWING,
        roll_rule               = BIZDAY_ROLL_RULE.MOD_FOLLOWING,

        dc_convention       = DAY_COUNT_CONVENTION.ACT365,
        compounding         = COMPOUNDING.SIMPLE,

        fixing_frequency    = RDate('1B'),

        #-- floating leg
        tenor_frequency     = TENOR_FREQUENCY.YEAR,
        fixing_convention   = FIXING_CONVENTION.IN_ARREARS,

        #-- fixed leg
        fixed_leg_swap_dc_convention    = DAY_COUNT_CONVENTION.ACT365,
        fixed_leg_swap_compounding      = COMPOUNDING.SIMPLE,
        fixed_leg_swap_tenor_frequency  = TENOR_FREQUENCY.YEAR
    ),
    dict(
        mkt_name                = 'CORRA',
        ccy                     = 'CAD',
        calendar                = 'CA|',

        settle_offset           = RDate('2B'),
        roll_rule_to_settle     = BIZDAY_ROLL_RULE.FOLLOWING,
        settlement_calendar     = 'CA|',
        spot_offset             = RDate('1B'),
        fixing_offset           = RDate('-1B'),
        roll_rule_for_fixing    = BIZDAY_ROLL_RULE.FOLLOWING,
        roll_rule               = BIZDAY_ROLL_RULE.MOD_FOLLOWING,

        dc_convention           = DAY_COUNT_CONVENTION.ACT365,
        compounding             = COMPOUNDING.SIMPLE,

        fixing_frequency        = RDate('1B'),

        #-- floating leg
        tenor_frequency         = TENOR_FREQUENCY.YEAR,
        fixing_convention       = FIXING_CONVENTION.IN_ARREARS,

        #-- fixed leg
        fixed_leg_swap_dc_convention    = DAY_COUNT_CONVENTION.ACT365,
        fixed_leg_swap_compounding      = COMPOUNDING.SIMPLE,
        fixed_leg_swap_tenor_frequency  = TENOR_FREQUENCY.YEAR
    ),
    ## ESTR: as Strata's EUR-FIXED-1Y-ESTR-OIS (ACT/360, 2-day payment and spot lags; some desks pay with a 1-day lag)
    dict(
        mkt_name    = 'ESTR',
        ccy         = 'EUR',
        calendar    = 'EUTA|',

        settle_offset           = RDate('2B'),
        roll_rule_to_settle     = BIZDAY_ROLL_RULE.FOLLOWING,
        settlement_calendar     = 'EUTA|',
        spot_offset             = RDate('2B'),
        fixing_offset           = RDate('-1B'),
        roll_rule_for_fixing    = BIZDAY_ROLL_RULE.FOLLOWING,
        roll_rule               = BIZDAY_ROLL_RULE.MOD_FOLLOWING,

        dc_convention   = DAY_COUNT_CONVENTION.ACT360,
        compounding     = COMPOUNDING.SIMPLE,

        fixing_frequency = RDate('1B'),

        #-- floating leg
        tenor_frequency     = TENOR_FREQUENCY.YEAR,
        fixing_convention   = FIXING_CONVENTION.IN_ARREARS,

        #-- fixed leg
        fixed_leg_swap_dc_convention    = DAY_COUNT_CONVENTION.ACT360,
        fixed_leg_swap_compounding      = COMPOUNDING.SIMPLE,
        fixed_leg_swap_tenor_frequency  = TENOR_FREQUENCY.YEAR
    ),
    ## SARON: as Strata's CHF-FIXED-1Y-SARON-OIS (ACT/360, 2-day payment and spot lags)
    dict(
        mkt_name    = 'SARON',
        ccy         = 'CHF',
        calendar    = 'SZ|',

        settle_offset           = RDate('2B'),
        roll_rule_to_settle     = BIZDAY_ROLL_RULE.FOLLOWING,
        settlement_calendar     = 'SZ|',
        spot_offset             = RDate('2B'),
        fixing_offset           = RDate('-1B'),
        roll_rule_for_fixing    = BIZDAY_ROLL_RULE.FOLLOWING,
        roll_rule               = BIZDAY_ROLL_RULE.MOD_FOLLOWING,

        dc_convention   = DAY_COUNT_CONVENTION.ACT360,
        compounding     = COMPOUNDING.SIMPLE,

        fixing_frequency = RDate('1B'),

        #-- floating leg
        tenor_frequency     = TENOR_FREQUENCY.YEAR,
        fixing_convention   = FIXING_CONVENTION.IN_ARREARS,

        #-- fixed leg
        fixed_leg_swap_dc_convention    = DAY_COUNT_CONVENTION.ACT360,
        fixed_leg_swap_compounding      = COMPOUNDING.SIMPLE,
        fixed_leg_swap_tenor_frequency  = TENOR_FREQUENCY.YEAR
    ),
    ## AONIA, NZIONA: PLUGS for pricing, TO BE VERIFIED. ACT/365F, paid annually (at maturity under a year), Modified Following
    dict(
        mkt_name    = 'AONIA',
        ccy         = 'AUD',
        calendar    = 'AU|',

        settle_offset           = RDate('2B'),      ## AFMA (Jun 2020): paid 2 bizdays after maturity
        roll_rule_to_settle     = BIZDAY_ROLL_RULE.FOLLOWING,
        settlement_calendar     = 'AU|',
        spot_offset             = RDate('1B'),      ## AFMA: domestic swaps start the next bizday after dealing
        fixing_offset           = RDate('-1B'),
        roll_rule_for_fixing    = BIZDAY_ROLL_RULE.FOLLOWING,
        roll_rule               = BIZDAY_ROLL_RULE.MOD_FOLLOWING,

        dc_convention   = DAY_COUNT_CONVENTION.ACT365,
        compounding     = COMPOUNDING.SIMPLE,

        fixing_frequency = RDate('1B'),

        #-- floating leg
        tenor_frequency     = TENOR_FREQUENCY.YEAR,
        fixing_convention   = FIXING_CONVENTION.IN_ARREARS,

        #-- fixed leg
        fixed_leg_swap_dc_convention    = DAY_COUNT_CONVENTION.ACT365,
        fixed_leg_swap_compounding      = COMPOUNDING.SIMPLE,
        fixed_leg_swap_tenor_frequency  = TENOR_FREQUENCY.YEAR
    ),
    dict(
        mkt_name    = 'NZIONA',
        ccy         = 'NZD',
        calendar    = 'NZ|',                        ## Strata: Auckland and Wellington

        settle_offset           = RDate('2B'),      ## 2 bizdays (NZFMA, as cited by Clarus)
        roll_rule_to_settle     = BIZDAY_ROLL_RULE.FOLLOWING,
        settlement_calendar     = 'NZ|',
        spot_offset             = RDate('2B'),      ## UNVERIFIED
        fixing_offset           = RDate('-1B'),
        roll_rule_for_fixing    = BIZDAY_ROLL_RULE.FOLLOWING,
        roll_rule               = BIZDAY_ROLL_RULE.MOD_FOLLOWING,

        dc_convention   = DAY_COUNT_CONVENTION.ACT365,
        compounding     = COMPOUNDING.SIMPLE,

        fixing_frequency = RDate('1B'),

        #-- floating leg
        tenor_frequency     = TENOR_FREQUENCY.YEAR,
        fixing_convention   = FIXING_CONVENTION.IN_ARREARS,

        #-- fixed leg
        fixed_leg_swap_dc_convention    = DAY_COUNT_CONVENTION.ACT365,
        fixed_leg_swap_compounding      = COMPOUNDING.SIMPLE,
        fixed_leg_swap_tenor_frequency  = TENOR_FREQUENCY.YEAR
    ),
)

def run():
    with CONVERT_VALUES_ON():
        DataCreator.create(IRRateMktConventions, data)


if __name__ == '__main__':
    run()
