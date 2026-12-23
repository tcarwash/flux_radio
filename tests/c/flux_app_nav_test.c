#include "c/common/flux_app_nav.h"
#include <assert.h>

int main(void){
    const flux_app_id_t home[]={FLUX_APP_RX_STATUS,FLUX_APP_SPECTRUM,
        FLUX_APP_INFO,FLUX_APP_LEAVE,FLUX_APP_HOME,FLUX_APP_HOME,FLUX_APP_HOME};
    const flux_app_id_t parent[]={FLUX_APP_LEAVE,FLUX_APP_LAUNCHER,FLUX_APP_LAUNCHER,
        FLUX_APP_LAUNCHER,FLUX_APP_LAUNCHER,FLUX_APP_LAUNCHER,FLUX_APP_LAUNCHER,
        FLUX_APP_LAUNCHER,FLUX_APP_LAUNCHER,FLUX_APP_LAUNCHER,FLUX_APP_LAUNCHER,
        FLUX_APP_LAUNCHER,FLUX_APP_LAUNCHER,FLUX_APP_HOME};
    for(unsigned i=0;i<256;i++){
        assert(flux_app_home_target(i)==(i<FLUX_HOME_COUNT?home[i]:FLUX_APP_HOME));
        assert(flux_app_parent((flux_app_id_t)i)==(i<FLUX_APP_COUNT?parent[i]:FLUX_APP_LEAVE));
        assert(flux_app_background_rx((flux_app_id_t)i)==
            (i==FLUX_APP_INFO||i==FLUX_APP_LAUNCHER||i==FLUX_APP_DASHBOARD||(i>=FLUX_APP_MODULES&&i<FLUX_APP_EXPLORE)));
        for(unsigned k=0;k<256;k++)
            for(unsigned event=0;event<4;event++){
                flux_app_id_t expected=(flux_app_id_t)i;
                if(i==FLUX_APP_INFO&&event==FLUX_KEY_PRESS){
                    switch(k){
                        case FLUX_KEY_MENU:expected=FLUX_APP_MODULES;break;
                        case '0':expected=FLUX_APP_SETTINGS;break;
                        case '1':expected=FLUX_APP_MEMORIES;break;
                        case '2':expected=FLUX_APP_SNAPSHOT;break;
                        case '3':expected=FLUX_APP_PALETTE;break;
                        case '4':expected=FLUX_APP_EXPLORE;break;
                        case '5':expected=FLUX_APP_EXPLORE_BANDS;break;
                        case '6':expected=FLUX_APP_SMART_SCAN;break;
                        case '7':expected=FLUX_APP_DASHBOARD;break;
                    }
                }
                assert(flux_app_info_target((flux_app_id_t)i,
                    (flux_key_event_t){event,k})==expected);
            }
    }
    return 0;
}
