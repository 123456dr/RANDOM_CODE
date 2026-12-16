// 
#include<bits/stdc++.h>
using namespace std;
#define int long long

void solve(){
    int n;
    while(cin>>n){
        vector<int>val(n);
        for(auto &i:val)cin>>i;

        auto ms = [&](int l, int mid, int r) -> void{
            vector<int>tmp(n);
            tmp = val;
            int lid = l, rid = mid+1;
            int i = 0;
            for( i=l; i<=r && lid<=mid && rid<=r;i++){
                if(val[lid] < val[rid]){
                    tmp[i] = val[lid++];
                }
                else{
                    tmp[i] = val[rid++];
                }
            }
            for(int ii=lid;ii<=mid;ii++){
                tmp[i++] = val[ii];
            }
            for(int ii=rid;ii<=r;ii++){
                tmp[i++] = val[ii];
            }
            val = tmp;
            for(auto i:val)cout<<i<<" ";cout<<endl;
        };
        auto m = [&](auto &self, int l, int r) -> void{
            if(l >= r)return;
            int mid = l + (r-l)/2;
            self(self, l, mid);
            self(self, mid+1, r);
            ms(l, mid, r);
        };
        m(m, 0, n-1);
    }
}

signed main(){
    ios::sync_with_stdio(0);
    cin.tie(0);int t = 1;
    //cin>>t;
    while(t--)solve();
    return 0;
}