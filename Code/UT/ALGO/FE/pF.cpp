// 
#include<bits/stdc++.h>
using namespace std;
#define int long long

void solve(){
    int n;
    while(cin>>n && n){
        vector<int>val(n);
        int x;
        for(auto &i:val)cin>>x>>i;
        sort(val.begin(), val.end());
        int ans = 0;
        auto f = [&]() -> void{
            int a=0, b=0;
            for(auto i:val)a+=abs(i-val[n/2]);
            for(auto i:val)b+=abs(i-val[n/2-1]);
            if(a<b)cout<<val[n/2]<<" "<<a<<endl;
            else cout<<val[n/2-1]<<" "<<b<<endl;
        };
        if(n&1){
            cout<<val[n/2]<<" ";
            for(auto i:val)ans+=abs(i-val[n/2]);
            cout<<ans<<endl;
        }
        else {
            f();
        }

    }
}

signed main(){
    ios::sync_with_stdio(0);
    cin.tie(0);int t = 1;
    //cin>>t;
    while(t--)solve();
    return 0;
}